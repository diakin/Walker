// The hangar on the server (stage 4, 03.12.2026): weapons, the robots of the bays and
// of the storage of a pilot, the operations of the hangar of the game and their rules
// (the same as in code/q3_ui/ui_hangar.c and ui_account.c, the numbers from the catalog).
//
// The model follows account_t of the game: weapons in order, a slot keeps the index of
// a weapon (-1 - empty), so the account goes to the game in its own .acc format and the
// game names weapons and robots by their indices. Every change raises the revision of
// the account; a request with an old revision is refused (409 stale) - the game takes
// the account again.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"fmt"
	"net/http"
	"strings"
)

type HangarWeapon struct {
	Type       string `json:"type"`
	Level      int    `json:"level"`
	Upgrading  bool   `json:"upgrading"`
	UpgradeEnd int64  `json:"upgrade_end"`
	Paid       int    `json:"paid"`
}

type HangarRobot struct {
	Type       string `json:"type"`
	Level      int    `json:"level"`
	Upgrading  bool   `json:"upgrading"`
	UpgradeEnd int64  `json:"upgrade_end"`
	Slots      [3]int `json:"slots"` // weapon indices, -1 - empty
	Paint      int    `json:"paint"` // index in the paints of the catalog
	Color      int    `json:"color"` // 0xRRGGBB of the COLOR paint
	Paid       int    `json:"paid"`
}

type Hangar struct {
	Weapons []HangarWeapon `json:"weapons"`
	Robots  []HangarRobot  `json:"robots"` // the bays
	Stored  []HangarRobot  `json:"stored"` // the storage
}

// hangarState: the account and its hangar while an operation changes them
type hangarState struct {
	account *Account
	hangar  *Hangar
	catalog *Catalog
	now     int64
	message string // for the game: "K7 is in bay 2"
}

func hangarError(word, message string) error {
	return newAuthError(http.StatusBadRequest, word, message)
}

// --- the building blocks (ui_account.c) ---

func (state *hangarState) addWeapon(weaponType string, level int) int {
	state.hangar.Weapons = append(state.hangar.Weapons, HangarWeapon{Type: weaponType, Level: clampLevel(level, state.catalog.WeaponLevels)})
	return len(state.hangar.Weapons) - 1
}

// newRobot: Account_FillRobot - level 1 and new weapons of its default set in the slots
func (state *hangarState) newRobot(info *CatalogRobot) HangarRobot {
	robot := HangarRobot{Type: info.ID, Level: 1, Color: info.DefaultColor, Slots: [3]int{-1, -1, -1}}
	for slot, weaponType := range info.DefaultWeapons {
		if weaponType != "" && slot < len(robot.Slots) {
			robot.Slots[slot] = state.addWeapon(weaponType, 1)
		}
	}
	return robot
}

// allRobots: the bays, then the storage (the order of Account_Check)
func (state *hangarState) allRobots() []*HangarRobot {
	robots := make([]*HangarRobot, 0, len(state.hangar.Robots)+len(state.hangar.Stored))
	for index := range state.hangar.Robots {
		robots = append(robots, &state.hangar.Robots[index])
	}
	for index := range state.hangar.Stored {
		robots = append(robots, &state.hangar.Stored[index])
	}
	return robots
}

// carrier: UI_AccountWeaponCarrier - the robot and slot that carry the weapon
func (state *hangarState) carrier(weapon int) (*HangarRobot, int) {
	for _, robot := range state.allRobots() {
		for slot, mounted := range robot.Slots {
			if mounted == weapon {
				return robot, slot
			}
		}
	}
	return nil, -1
}

func (state *hangarState) weaponFits(robot *HangarRobot, slot, weapon int) bool {
	info := state.catalog.robotByID[robot.Type]
	weaponInfo := state.catalog.weaponByID[state.hangar.Weapons[weapon].Type]
	return info != nil && weaponInfo != nil && slot >= 0 && slot < len(info.Slots) && info.Slots[slot] == weaponInfo.Class
}

// spend: Hangar_Spend
func (state *hangarState) spend(points, credits int) error {
	if state.account.Points < points {
		return hangarError("not_enough_points", fmt.Sprintf("Not enough development points: %d more needed", points-state.account.Points))
	}
	if state.account.Currency < credits {
		return hangarError("not_enough_credits", fmt.Sprintf("Not enough credits: %d more needed", credits-state.account.Currency))
	}
	state.account.Points -= points
	state.account.Currency -= credits
	return nil
}

// finishUpgrades: the upgrades whose time is up (UI_AccountUpdate); true when something changed
func (state *hangarState) finishUpgrades() bool {
	changed := false
	for _, robot := range state.allRobots() {
		if robot.Upgrading && state.now >= robot.UpgradeEnd {
			robot.Level = clampLevel(robot.Level+1, state.catalog.RobotLevels)
			robot.Upgrading, robot.UpgradeEnd, changed = false, 0, true
		}
	}
	for index := range state.hangar.Weapons {
		weapon := &state.hangar.Weapons[index]
		if weapon.Upgrading && state.now >= weapon.UpgradeEnd {
			weapon.Level = clampLevel(weapon.Level+1, state.catalog.WeaponLevels)
			weapon.Upgrading, weapon.UpgradeEnd, changed = false, 0, true
		}
	}
	return changed
}

// --- checks of the indices of a request ---

func (state *hangarState) bayRobot(bay int) (*HangarRobot, error) {
	if bay < 0 || bay >= len(state.hangar.Robots) {
		return nil, hangarError("bad_bay", fmt.Sprintf("no robot in bay %d", bay+1))
	}
	return &state.hangar.Robots[bay], nil
}

func (state *hangarState) checkWeapon(weapon int) error {
	if weapon < 0 || weapon >= len(state.hangar.Weapons) {
		return hangarError("bad_weapon", fmt.Sprintf("no weapon %d", weapon))
	}
	return nil
}

// --- the operations (ui_hangar.c) ---

// hangarRequest: the fields of all operations; -1 - not given
type hangarRequest struct {
	Revision int64  `json:"revision"`
	Type     string `json:"type"`   // buy_robot, buy_weapon: the id from the catalog
	Bay      int    `json:"bay"`    // index of a bay
	Slot     int    `json:"slot"`   // index of a slot of the robot of the bay
	Weapon   int    `json:"weapon"` // index of a weapon
	Stored   int    `json:"stored"` // index of a storage robot
	Target   string `json:"target"` // upgrade, sell: "robot" (the robot of Bay) or "weapon" (Weapon)
	Paint    int    `json:"paint"`
	Color    int    `json:"color"`
}

func newHangarRequest() *hangarRequest {
	return &hangarRequest{Bay: -1, Slot: -1, Weapon: -1, Stored: -1, Paint: -1, Color: -1}
}

// buyRobot: the shop (Hangar_CardChosen, Hangar_Buy) - into the hangar while it has room,
// then into the storage (UI_AccountTakeRobot); free while shop_free is 1 (ui_shopFree)
func (state *hangarState) buyRobot(input *hangarRequest, shopFree bool) error {
	info := state.catalog.robotByID[input.Type]
	if info == nil {
		return hangarError("bad_type", "no such robot")
	}
	if len(state.hangar.Robots) >= state.catalog.HangarSize && len(state.hangar.Stored) >= storageSize {
		return hangarError("storage_full", fmt.Sprintf("The storage is full (%d robots)", storageSize))
	}
	if len(state.hangar.Weapons)+len(info.Slots) > maxAccountWeapons {
		return hangarError("weapon_store_full", "The weapon store is full")
	}
	price := info.Price
	if shopFree {
		price = 0
	}
	if err := state.spend(0, price); err != nil {
		return err
	}
	robot := state.newRobot(info)
	robot.Paid = price
	if len(state.hangar.Robots) < state.catalog.HangarSize {
		state.hangar.Robots = append(state.hangar.Robots, robot)
		state.message = fmt.Sprintf("%s is in bay %d", info.Title, len(state.hangar.Robots))
	} else {
		state.hangar.Stored = append(state.hangar.Stored, robot)
		state.message = info.Title + " went to the storage"
	}
	return nil
}

// buyWeapon: a weapon of the shop into the store, or (Bay and Slot given) straight into a
// slot (the weapon list of a slot, Hangar_Choose CHOICE_BUY)
func (state *hangarState) buyWeapon(input *hangarRequest) error {
	info := state.catalog.weaponByID[input.Type]
	if info == nil {
		return hangarError("bad_type", "no such weapon")
	}
	var robot *HangarRobot
	if input.Bay >= 0 {
		var err error
		if robot, err = state.bayRobot(input.Bay); err != nil {
			return err
		}
		robotInfo := state.catalog.robotByID[robot.Type]
		if input.Slot < 0 || input.Slot >= len(robotInfo.Slots) || robotInfo.Slots[input.Slot] != info.Class {
			return hangarError("wrong_slot", fmt.Sprintf("%s does not fit slot %d of %s", info.Title, input.Slot+1, robotInfo.Title))
		}
	}
	if len(state.hangar.Weapons) >= maxAccountWeapons {
		return hangarError("weapon_store_full", "The weapon store is full")
	}
	if err := state.spend(0, info.Price); err != nil {
		return err
	}
	weapon := state.addWeapon(info.ID, 1)
	state.hangar.Weapons[weapon].Paid = info.Price
	if robot != nil {
		robot.Slots[input.Slot] = weapon
		state.message = fmt.Sprintf("%s is in slot %d", info.Title, input.Slot+1)
	} else {
		state.message = info.Title + " went to the storage"
	}
	return nil
}

// mount: an owned weapon into a slot of the robot of a bay, taken off the robot that
// carries it (Hangar_Choose CHOICE_OWN, the storage list); Weapon -1 empties the slot
func (state *hangarState) mount(input *hangarRequest) error {
	robot, err := state.bayRobot(input.Bay)
	if err != nil {
		return err
	}
	info := state.catalog.robotByID[robot.Type]
	if input.Slot < 0 || input.Slot >= len(info.Slots) {
		return hangarError("bad_slot", fmt.Sprintf("%s has no slot %d", info.Title, input.Slot+1))
	}
	if input.Weapon < 0 {
		robot.Slots[input.Slot] = -1
		return nil
	}
	if err := state.checkWeapon(input.Weapon); err != nil {
		return err
	}
	if !state.weaponFits(robot, input.Slot, input.Weapon) {
		return hangarError("wrong_slot", fmt.Sprintf("the weapon does not fit slot %d of %s", input.Slot+1, info.Title))
	}
	if carrier, slot := state.carrier(input.Weapon); carrier != nil {
		carrier.Slots[slot] = -1
	}
	robot.Slots[input.Slot] = input.Weapon
	return nil
}

// swapStored: UI_AccountSwapStored - a storage robot into a bay (the robot there goes to
// its place in the storage); Bay -1 or an empty bay: the first free bay
func (state *hangarState) swapStored(input *hangarRequest) error {
	if input.Stored < 0 || input.Stored >= len(state.hangar.Stored) {
		return hangarError("bad_stored", "no such robot in the storage")
	}
	robot := state.hangar.Stored[input.Stored]
	title := state.catalog.robotByID[robot.Type].Title
	if input.Bay < 0 || input.Bay >= len(state.hangar.Robots) {
		if len(state.hangar.Robots) >= state.catalog.HangarSize {
			return hangarError("hangar_full", "The hangar is full")
		}
		state.hangar.Robots = append(state.hangar.Robots, robot)
		state.hangar.Stored = append(state.hangar.Stored[:input.Stored], state.hangar.Stored[input.Stored+1:]...)
		state.message = fmt.Sprintf("%s is in bay %d", title, len(state.hangar.Robots))
		return nil
	}
	state.hangar.Stored[input.Stored] = state.hangar.Robots[input.Bay]
	state.hangar.Robots[input.Bay] = robot
	state.message = fmt.Sprintf("%s is in bay %d", title, input.Bay+1)
	return nil
}

// upgrade: Hangar_UpgradeRobot, Hangar_UpgradeWeapon - starts an upgrade for points, or
// finishes the running one for credits
func (state *hangarState) upgrade(input *hangarRequest) error {
	var level, maximum, cost *int
	var upgrading *bool
	var upgradeEnd *int64
	pointCost := 0
	switch input.Target {
	case "robot":
		robot, err := state.bayRobot(input.Bay)
		if err != nil {
			return err
		}
		level, upgrading, upgradeEnd = &robot.Level, &robot.Upgrading, &robot.UpgradeEnd
		maximum = &state.catalog.RobotLevels
		pointCost = state.catalog.RobotUpgradeCostAt(robot.Level)
	case "weapon":
		if err := state.checkWeapon(input.Weapon); err != nil {
			return err
		}
		weapon := &state.hangar.Weapons[input.Weapon]
		level, upgrading, upgradeEnd = &weapon.Level, &weapon.Upgrading, &weapon.UpgradeEnd
		maximum = &state.catalog.WeaponLevels
		pointCost = state.catalog.WeaponUpgradeCostAt(state.catalog.weaponByID[weapon.Type], weapon.Level)
	default:
		return hangarError("bad_target", `target: "robot" or "weapon"`)
	}
	cost = &pointCost
	if *upgrading {
		if err := state.spend(0, SpeedUpCost(*upgradeEnd-state.now)); err != nil {
			return err
		}
		*upgradeEnd = state.now
		state.finishUpgrades()
		return nil
	}
	if *level >= *maximum {
		return hangarError("max_level", "the highest level")
	}
	if err := state.spend(*cost, 0); err != nil {
		return err
	}
	*upgrading = true
	*upgradeEnd = state.now + int64(state.catalog.UpgradeTimeAt(*level))
	return nil
}

// sell: Hangar_SellAction - SELL_SHARE percent of what was paid; a sold robot leaves its
// weapons in the store; a sold weapon leaves its slot empty, the weapons after it move
// one index down (UI_AccountRemoveWeapon)
func (state *hangarState) sell(input *hangarRequest) error {
	switch input.Target {
	case "robot":
		robot, err := state.bayRobot(input.Bay)
		if err != nil {
			return err
		}
		if len(state.hangar.Robots) < 2 {
			return hangarError("last_robot", "The last robot of the hangar is not sold")
		}
		if robot.Upgrading {
			return hangarError("upgrading", "The robot is being upgraded")
		}
		sum := robot.Paid * sellShare / 100
		title := state.catalog.robotByID[robot.Type].Title
		state.hangar.Robots = append(state.hangar.Robots[:input.Bay], state.hangar.Robots[input.Bay+1:]...)
		state.account.Currency += sum
		state.message = fmt.Sprintf("%s sold: +%d CR, its weapons are in the store", title, sum)
	case "weapon":
		if err := state.checkWeapon(input.Weapon); err != nil {
			return err
		}
		weapon := state.hangar.Weapons[input.Weapon]
		if weapon.Upgrading {
			return hangarError("upgrading", "The weapon is being upgraded")
		}
		for _, robot := range state.allRobots() {
			for slot, mounted := range robot.Slots {
				if mounted == input.Weapon {
					robot.Slots[slot] = -1
				} else if mounted > input.Weapon {
					robot.Slots[slot]--
				}
			}
		}
		state.hangar.Weapons = append(state.hangar.Weapons[:input.Weapon], state.hangar.Weapons[input.Weapon+1:]...)
		sum := weapon.Paid * sellShare / 100
		state.account.Currency += sum
		state.message = fmt.Sprintf("%s sold: +%d CR", state.catalog.weaponByID[weapon.Type].Title, sum)
	default:
		return hangarError("bad_target", `target: "robot" or "weapon"`)
	}
	return nil
}

// paint: the paint and the colour of the COLOR paint of the robot of a bay (whether the
// robot has the skins of a paint, the game checks: Hangar_PaintExists)
func (state *hangarState) paint(input *hangarRequest) error {
	robot, err := state.bayRobot(input.Bay)
	if err != nil {
		return err
	}
	if input.Paint >= 0 {
		if input.Paint >= len(state.catalog.Paints) {
			return hangarError("bad_paint", "no such paint")
		}
		robot.Paint = input.Paint
	}
	if input.Color >= 0 {
		if input.Color > 0xffffff {
			return hangarError("bad_color", "the colour: 0 to 0xffffff")
		}
		robot.Color = input.Color
	}
	return nil
}

// --- the .acc format of the game (Account_Write in ui_account.c) ---

func (state *hangarState) accText(revision int64) string {
	var text strings.Builder
	account, catalog := state.account, state.catalog
	fmt.Fprintf(&text, "walker_account 2\nnick \"%s\"\nlevel %d\nxp %d\ncurrency %d\npoints %d\nlastReward \"%s\"\n",
		account.Nick, account.Level, account.XP, account.Currency, account.Points, account.LastReward)
	for _, weapon := range state.hangar.Weapons {
		fmt.Fprintf(&text, "weapon %s %d %d %d %d\n", weapon.Type, weapon.Level, boolNumber(weapon.Upgrading), weapon.UpgradeEnd, weapon.Paid)
	}
	writeRobot := func(kind string, robot HangarRobot) {
		paint := "default"
		if robot.Paint >= 0 && robot.Paint < len(catalog.Paints) {
			paint = catalog.Paints[robot.Paint]
		}
		fmt.Fprintf(&text, "%s %s %d %d %d %d %d %d %s %06x %d\n", kind, robot.Type, robot.Level, boolNumber(robot.Upgrading),
			robot.UpgradeEnd, robot.Slots[0], robot.Slots[1], robot.Slots[2], paint, robot.Color, robot.Paid)
	}
	for _, robot := range state.hangar.Robots {
		writeRobot("robot", robot)
	}
	for _, robot := range state.hangar.Stored {
		writeRobot("stored", robot)
	}
	// for the online mode of the game (stage 5): the revision for the next request, the
	// time of the server (the game counts the time left of the upgrades by it) and what the
	// operation did ("K7 is in bay 2")
	fmt.Fprintf(&text, "revision %d\nserverTime %d\n", revision, state.now)
	if state.message != "" {
		fmt.Fprintf(&text, "message \"%s\"\n", strings.ReplaceAll(state.message, "\"", "'"))
	}
	return text.String()
}

func boolNumber(value bool) int {
	if value {
		return 1
	}
	return 0
}
