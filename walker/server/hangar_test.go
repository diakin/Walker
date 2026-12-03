// Tests of the hangar (stage 4): the constants against the C sources of the game, the
// catalog, the operations and their rules (go test).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"testing"
	"time"
)

// cDefine: the number of "#define name number" in a source of the game
func cDefine(test *testing.T, file, name string) int {
	test.Helper()
	source, err := os.ReadFile(filepath.Join("..", "..", "code", file))
	if err != nil {
		test.Skipf("no sources of the game: %v", err)
	}
	match := regexp.MustCompile(`(?m)^#define\s+` + name + `\s+(\d+)`).FindSubmatch(source)
	if match == nil {
		test.Fatalf("%s: no #define %s", file, name)
	}
	value, _ := strconv.Atoi(string(match[1]))
	return value
}

func TestGameConstants(test *testing.T) {
	checks := []struct {
		file, name string
		value      int
	}{
		{"q3_ui/ui_account.c", "START_CURRENCY", startCurrency},
		{"q3_ui/ui_local.h", "MAX_ACCOUNT_WEAPONS", maxAccountWeapons},
		{"q3_ui/ui_local.h", "ROBOT_STORAGE_SIZE", storageSize},
		{"q3_ui/ui_hangar.c", "SELL_SHARE", sellShare},
	}
	for _, check := range checks {
		if value := cDefine(test, check.file, check.name); value != check.value {
			test.Errorf("%s %s = %d, the server has %d", check.file, check.name, value, check.value)
		}
	}
}

func TestCatalog(test *testing.T) {
	catalog, err := LoadCatalog()
	if err != nil {
		test.Fatal(err)
	}
	for _, sample := range catalog.SpeedUpSamples {
		if cost := SpeedUpCost(int64(sample[0])); cost != sample[1] {
			test.Errorf("SpeedUpCost(%d) = %d, BG_SpeedUpCost %d", sample[0], cost, sample[1])
		}
	}
	k7 := catalog.robotByID["k7"]
	if k7 == nil || k7.Price != 3000 || len(k7.Slots) != 2 || k7.DefaultWeapons[0] != "osa" {
		test.Fatalf("k7: %+v", k7)
	}
	if catalog.UpgradeTimeAt(1) != 600 || catalog.RobotUpgradeCostAt(1) != 60 || catalog.HangarSize != 5 {
		test.Fatalf("tables: %v %v", catalog.UpgradeTime, catalog.RobotUpgradeCost)
	}
	// the catalog must be the one of the current tables: build.sh prints it again
	source, err := os.ReadFile(filepath.Join("..", "..", "code", "game", "bg_robots.c"))
	if err == nil {
		for _, weapon := range catalog.Weapons {
			if !strings.Contains(string(source), `"`+weapon.ID+`"`) {
				test.Errorf("weapon %s is not in bg_robots.c", weapon.ID)
			}
		}
	}
}

// hangarCall: an operation with the revision of the last answer
func (harness *testServer) hangarCall(test *testing.T, token, operation string, revision float64, body map[string]interface{}) (int, map[string]interface{}) {
	if body == nil {
		body = map[string]interface{}{}
	}
	body["revision"] = revision
	return harness.call(test, "POST", "/hangar/"+operation, token, body)
}

func hangarOf(answer map[string]interface{}) (map[string]interface{}, []interface{}, []interface{}, []interface{}) {
	hangar := answer["hangar"].(map[string]interface{})
	return answer["account"].(map[string]interface{}), hangar["weapons"].([]interface{}), hangar["robots"].([]interface{}), hangar["stored"].([]interface{})
}

func slotsOf(robot interface{}) string {
	return fmt.Sprint(robot.(map[string]interface{})["slots"])
}

func field(item interface{}, name string) interface{} {
	return item.(map[string]interface{})[name]
}

func TestHangarOperations(test *testing.T) {
	harness := newTestServer(test)
	token := registerAndConfirm(test, harness, "pilot@example.com", "Shell", "secret123")

	// the first reading gives K7 with two OSA, 1500 credits
	status, answer := harness.call(test, "GET", "/hangar", token, nil)
	expect(test, status, answer, 200, "")
	account, weapons, robots, _ := hangarOf(answer)
	revision := answer["revision"].(float64)
	if len(robots) != 1 || field(robots[0], "type") != "k7" || len(weapons) != 2 || slotsOf(robots[0]) != "[0 1 -1]" ||
		account["currency"].(float64) != 1500 || revision != 1 {
		test.Fatalf("first hangar: %v", answer)
	}
	// no session; an old revision; not enough credits
	status, answer = harness.call(test, "GET", "/hangar", "", nil)
	expect(test, status, answer, 401, "unauthorized")
	status, answer = harness.hangarCall(test, token, "buy_weapon", revision+5, map[string]interface{}{"type": "osa"})
	expect(test, status, answer, 409, "stale")
	status, answer = harness.hangarCall(test, token, "buy_weapon", revision, map[string]interface{}{"type": "shmel"})
	expect(test, status, answer, 400, "not_enough_credits")
	status, answer = harness.hangarCall(test, token, "buy_robot", revision, map[string]interface{}{"type": "strizh"})
	expect(test, status, answer, 400, "not_enough_credits")

	// a weapon straight into a slot: the class must fit
	status, answer = harness.hangarCall(test, token, "buy_weapon", revision, map[string]interface{}{"type": "topor", "bay": 0, "slot": 0})
	expect(test, status, answer, 400, "wrong_slot")
	status, answer = harness.hangarCall(test, token, "buy_weapon", revision, map[string]interface{}{"type": "osa", "bay": 0, "slot": 1})
	expect(test, status, answer, 200, "")
	account, weapons, robots, _ = hangarOf(answer)
	if account["currency"].(float64) != 300 || len(weapons) != 3 || slotsOf(robots[0]) != "[0 2 -1]" || answer["revision"].(float64) != 2 {
		test.Fatalf("after buying OSA: %v", answer)
	}
	revision = 2

	// a free shop: STRIZH into bay 2
	harness.hangar.shopFree = true
	status, answer = harness.hangarCall(test, token, "buy_robot", revision, map[string]interface{}{"type": "strizh"})
	expect(test, status, answer, 200, "")
	revision++
	_, weapons, robots, _ = hangarOf(answer)
	if len(robots) != 2 || slotsOf(robots[1]) != "[3 -1 -1]" || answer["message"] != "STRIZH is in bay 2" {
		test.Fatalf("after STRIZH: %v", answer)
	}
	// the OSA of STRIZH onto K7: STRIZH loses it
	status, answer = harness.hangarCall(test, token, "mount", revision, map[string]interface{}{"bay": 0, "slot": 0, "weapon": 3})
	expect(test, status, answer, 200, "")
	revision++
	_, _, robots, _ = hangarOf(answer)
	if slotsOf(robots[0]) != "[3 2 -1]" || slotsOf(robots[1]) != "[-1 -1 -1]" {
		test.Fatalf("after mount: %v", answer)
	}
	// selling weapon 0 (free, in the store): the indices after it move down
	status, answer = harness.hangarCall(test, token, "sell", revision, map[string]interface{}{"target": "weapon", "weapon": 0})
	expect(test, status, answer, 200, "")
	revision++
	account, weapons, robots, _ = hangarOf(answer)
	if len(weapons) != 3 || slotsOf(robots[0]) != "[2 1 -1]" || account["currency"].(float64) != 300 {
		test.Fatalf("after selling weapon 0: %v", answer)
	}
	// selling the bought OSA (index 1 now): half of 1200
	status, answer = harness.hangarCall(test, token, "sell", revision, map[string]interface{}{"target": "weapon", "weapon": 1})
	expect(test, status, answer, 200, "")
	revision++
	account, _, robots, _ = hangarOf(answer)
	if account["currency"].(float64) != 900 || slotsOf(robots[0]) != "[1 -1 -1]" {
		test.Fatalf("after selling OSA: %v", answer)
	}

	// upgrades: points first
	status, answer = harness.hangarCall(test, token, "upgrade", revision, map[string]interface{}{"target": "robot", "bay": 0})
	expect(test, status, answer, 400, "not_enough_points")
	harness.auth.store.database.Exec(`UPDATE accounts SET points = 1000`)
	status, answer = harness.hangarCall(test, token, "upgrade", revision, map[string]interface{}{"target": "robot", "bay": 0})
	expect(test, status, answer, 200, "")
	revision++
	account, _, robots, _ = hangarOf(answer)
	start := harness.clock.Unix()
	if account["points"].(float64) != 940 || field(robots[0], "upgrading") != true || int64(field(robots[0], "upgrade_end").(float64)) != start+600 {
		test.Fatalf("upgrade start: %v", answer)
	}
	// 100 s later: the rest (500 s) for 9 credits
	harness.clock = harness.clock.Add(100 * time.Second)
	status, answer = harness.hangarCall(test, token, "upgrade", revision, map[string]interface{}{"target": "robot", "bay": 0})
	expect(test, status, answer, 200, "")
	revision++
	account, _, robots, _ = hangarOf(answer)
	if account["currency"].(float64) != 891 || field(robots[0], "level").(float64) != 2 || field(robots[0], "upgrading") != false {
		test.Fatalf("speed-up: %v", answer)
	}
	// an upgrade of a weapon finishes by itself; the revision stays
	status, answer = harness.hangarCall(test, token, "upgrade", revision, map[string]interface{}{"target": "weapon", "weapon": 1})
	expect(test, status, answer, 200, "")
	revision++
	harness.clock = harness.clock.Add(601 * time.Second)
	status, answer = harness.call(test, "GET", "/hangar", token, nil)
	_, weapons, _, _ = hangarOf(answer)
	if field(weapons[1], "level").(float64) != 2 || answer["revision"].(float64) != revision {
		test.Fatalf("finished weapon upgrade: %v", answer)
	}

	// paint; selling a robot; the last robot stays
	status, answer = harness.hangarCall(test, token, "paint", revision, map[string]interface{}{"bay": 0, "paint": 2, "color": 0x112233})
	expect(test, status, answer, 200, "")
	revision++
	status, answer = harness.hangarCall(test, token, "sell", revision, map[string]interface{}{"target": "robot", "bay": 1})
	expect(test, status, answer, 200, "")
	revision++
	status, answer = harness.hangarCall(test, token, "sell", revision, map[string]interface{}{"target": "robot", "bay": 0})
	expect(test, status, answer, 400, "last_robot")

	// a full hangar: the sixth robot goes to the storage, then swaps with bay 2
	for count := 0; count < 5; count++ {
		status, answer = harness.hangarCall(test, token, "buy_robot", revision, map[string]interface{}{"type": "molot"})
		expect(test, status, answer, 200, "")
		revision++
	}
	_, _, robots, stored := hangarOf(answer)
	if len(robots) != 5 || len(stored) != 1 || answer["message"] != "MOLOT went to the storage" {
		test.Fatalf("full hangar: %v", answer)
	}
	status, answer = harness.hangarCall(test, token, "buy_robot", revision, map[string]interface{}{"type": "strizh"})
	revision++
	status, answer = harness.hangarCall(test, token, "swap_stored", revision, map[string]interface{}{"stored": 1, "bay": 1})
	expect(test, status, answer, 200, "")
	revision++
	_, _, robots, stored = hangarOf(answer)
	if field(robots[1], "type") != "strizh" || field(stored[1], "type") != "molot" {
		test.Fatalf("swap: %v", answer)
	}

	// the .acc of the game
	request, _ := http.NewRequest("GET", harness.server.URL+"/hangar?format=acc", nil)
	request.Header.Set("Authorization", "Bearer "+token)
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		test.Fatal(err)
	}
	text, _ := io.ReadAll(response.Body)
	response.Body.Close()
	acc := string(text)
	for _, want := range []string{"walker_account 2\n", "nick \"Shell\"\n", "currency 891\n", "points 910\n",
		"robot k7 2 0 0 1 -1 -1 " + harness.hangar.catalog.Paints[2] + " 112233 0\n", "stored molot 1 0 0 ",
		fmt.Sprintf("revision %d\n", int(revision)), fmt.Sprintf("serverTime %d\n", harness.clock.Unix())} {
		if !strings.Contains(acc, want) {
			test.Fatalf("acc has no %q:\n%s", want, acc)
		}
	}

	// the ledger: every change of credits or points
	status, answer = harness.call(test, "GET", "/ledger", token, nil)
	lines := answer["ledger"].([]interface{})
	if len(lines) < 5 || field(lines[len(lines)-1], "operation") != "buy_weapon osa" || field(lines[len(lines)-1], "credits").(float64) != -1200 {
		test.Fatalf("ledger: %v", answer)
	}
}
