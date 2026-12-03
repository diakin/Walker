// The catalog of robots and weapons: catalog.json, printed by catalog/export_catalog.c
// from the tables of the game (code/game/bg_robots.c) and built into the program. The
// constants of the menu of the game that the catalog does not carry are below; the
// test TestGameConstants checks them against the C sources.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
)

//go:embed catalog.json
var catalogJSON []byte

const (
	storageSize       = 100  // ROBOT_STORAGE_SIZE, ui_local.h
	maxAccountWeapons = 300  // MAX_ACCOUNT_WEAPONS, ui_local.h
	sellShare         = 50   // SELL_SHARE, ui_hangar.c: percent of the price paid back
	startRobot        = "k7" // Account_New, ui_account.c: the robot of a new pilot
)

type CatalogRobot struct {
	ID             string   `json:"id"`
	Title          string   `json:"title"`
	Price          int      `json:"price"`
	Slots          []int    `json:"slots"` // the weapon class of every slot
	DefaultWeapons []string `json:"default_weapons"`
	DefaultColor   int      `json:"default_color"`
}

type CatalogWeapon struct {
	ID          string `json:"id"`
	Title       string `json:"title"`
	Class       int    `json:"class"`
	Price       int    `json:"price"`
	UpgradeCost []int  `json:"upgrade_cost"` // points from level N to N + 1, index N - 1
}

type Catalog struct {
	RobotLevels      int             `json:"robot_levels"`
	WeaponLevels     int             `json:"weapon_levels"`
	HangarSize       int             `json:"hangar_size"`
	MaxSlots         int             `json:"max_slots"`
	WeaponClasses    []string        `json:"weapon_classes"`
	Paints           []string        `json:"paints"`
	PaintColor       int             `json:"paint_color"`
	UpgradeTime      []int           `json:"upgrade_time"`       // seconds from level N to N + 1
	RobotUpgradeCost []int           `json:"robot_upgrade_cost"` // points from level N to N + 1
	SpeedUpSamples   [][2]int        `json:"speed_up_samples"`   // seconds left, credits (BG_SpeedUpCost)
	Robots           []CatalogRobot  `json:"robots"`
	Weapons          []CatalogWeapon `json:"weapons"`

	robotByID  map[string]*CatalogRobot
	weaponByID map[string]*CatalogWeapon
}

func LoadCatalog() (*Catalog, error) {
	catalog := &Catalog{}
	if err := json.Unmarshal(catalogJSON, catalog); err != nil {
		return nil, fmt.Errorf("catalog.json: %v", err)
	}
	catalog.robotByID = map[string]*CatalogRobot{}
	catalog.weaponByID = map[string]*CatalogWeapon{}
	for index := range catalog.Robots {
		catalog.robotByID[catalog.Robots[index].ID] = &catalog.Robots[index]
	}
	for index := range catalog.Weapons {
		catalog.weaponByID[catalog.Weapons[index].ID] = &catalog.Weapons[index]
	}
	if catalog.robotByID[startRobot] == nil || len(catalog.UpgradeTime) != catalog.RobotLevels-1 {
		return nil, fmt.Errorf("catalog.json: incomplete")
	}
	return catalog, nil
}

func clampLevel(level, maximum int) int {
	if level < 1 {
		return 1
	}
	if level > maximum {
		return maximum
	}
	return level
}

// UpgradeTimeAt: BG_UpgradeTime - seconds from level to level + 1
func (catalog *Catalog) UpgradeTimeAt(level int) int {
	return catalog.UpgradeTime[clampLevel(level, catalog.RobotLevels-1)-1]
}

// RobotUpgradeCostAt: BG_RobotUpgradeCost
func (catalog *Catalog) RobotUpgradeCostAt(level int) int {
	return catalog.RobotUpgradeCost[clampLevel(level, catalog.RobotLevels-1)-1]
}

// WeaponUpgradeCostAt: BG_WeaponUpgradeCost
func (catalog *Catalog) WeaponUpgradeCostAt(weapon *CatalogWeapon, level int) int {
	return weapon.UpgradeCost[clampLevel(level, catalog.WeaponLevels-1)-1]
}

// SpeedUpCost: BG_SpeedUpCost - one credit for each minute left
func SpeedUpCost(secondsLeft int64) int {
	if secondsLeft <= 0 {
		return 0
	}
	return int((secondsLeft + 59) / 60)
}
