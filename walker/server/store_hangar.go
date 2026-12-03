// Store: the hangar of an account (stage 4, 03.12.2026). An operation reads the account
// and its whole hangar in one transaction, changes them in memory (hangar.go) and
// writes them back; the ledger gets a line when credits or points change.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"database/sql"
	"fmt"
)

const (
	placeBay    = 0
	placeStored = 1
)

func loadHangar(transaction *sql.Tx, accountID int64) (*Hangar, error) {
	hangar := &Hangar{Weapons: []HangarWeapon{}, Robots: []HangarRobot{}, Stored: []HangarRobot{}}
	rows, err := transaction.Query(`SELECT type, level, upgrading, upgrade_end, paid FROM weapons WHERE account_id = ? ORDER BY position`, accountID)
	if err != nil {
		return nil, err
	}
	for rows.Next() {
		weapon := HangarWeapon{}
		if err := rows.Scan(&weapon.Type, &weapon.Level, &weapon.Upgrading, &weapon.UpgradeEnd, &weapon.Paid); err != nil {
			rows.Close()
			return nil, err
		}
		hangar.Weapons = append(hangar.Weapons, weapon)
	}
	rows.Close()
	rows, err = transaction.Query(`SELECT place, type, level, upgrading, upgrade_end, slot0, slot1, slot2, paint, color, paid
		FROM robots WHERE account_id = ? ORDER BY place, position`, accountID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	for rows.Next() {
		robot, place := HangarRobot{}, 0
		if err := rows.Scan(&place, &robot.Type, &robot.Level, &robot.Upgrading, &robot.UpgradeEnd, &robot.Slots[0], &robot.Slots[1],
			&robot.Slots[2], &robot.Paint, &robot.Color, &robot.Paid); err != nil {
			return nil, err
		}
		if place == placeBay {
			hangar.Robots = append(hangar.Robots, robot)
		} else {
			hangar.Stored = append(hangar.Stored, robot)
		}
	}
	return hangar, rows.Err()
}

func saveHangar(transaction *sql.Tx, accountID int64, hangar *Hangar) error {
	if _, err := transaction.Exec(`DELETE FROM weapons WHERE account_id = ?`, accountID); err != nil {
		return err
	}
	if _, err := transaction.Exec(`DELETE FROM robots WHERE account_id = ?`, accountID); err != nil {
		return err
	}
	for position, weapon := range hangar.Weapons {
		if _, err := transaction.Exec(`INSERT INTO weapons (account_id, position, type, level, upgrading, upgrade_end, paid) VALUES (?, ?, ?, ?, ?, ?, ?)`,
			accountID, position, weapon.Type, weapon.Level, weapon.Upgrading, weapon.UpgradeEnd, weapon.Paid); err != nil {
			return err
		}
	}
	saveRobots := func(place int, robots []HangarRobot) error {
		for position, robot := range robots {
			if _, err := transaction.Exec(`INSERT INTO robots (account_id, place, position, type, level, upgrading, upgrade_end,
				slot0, slot1, slot2, paint, color, paid) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
				accountID, place, position, robot.Type, robot.Level, robot.Upgrading, robot.UpgradeEnd,
				robot.Slots[0], robot.Slots[1], robot.Slots[2], robot.Paint, robot.Color, robot.Paid); err != nil {
				return err
			}
		}
		return nil
	}
	if err := saveRobots(placeBay, hangar.Robots); err != nil {
		return err
	}
	return saveRobots(placeStored, hangar.Stored)
}

// hangarChange: what an operation did with the account
type hangarChange int

const (
	hangarSame     hangarChange = iota // nothing to write
	hangarQuiet                        // written, the revision stays (finished upgrades, the first robot)
	hangarOperated                     // an operation: written, the revision grows
)

// WithHangar: the account and its hangar in one transaction; operate returns what it
// did, its error cancels everything; operation names the line of the ledger
func (store *Store) WithHangar(accountID int64, now int64, operation string,
	operate func(account *Account, hangar *Hangar) (hangarChange, error)) (*Account, *Hangar, error) {
	transaction, err := store.database.Begin()
	if err != nil {
		return nil, nil, err
	}
	defer transaction.Rollback()
	account, err := scanAccount(transaction.QueryRow(`SELECT `+accountColumns+` FROM accounts WHERE id = ?`, accountID))
	if err != nil {
		return nil, nil, err
	}
	hangar, err := loadHangar(transaction, accountID)
	if err != nil {
		return nil, nil, err
	}
	creditsBefore, pointsBefore := account.Currency, account.Points
	change, err := operate(account, hangar)
	if err != nil {
		return nil, nil, err
	}
	if change == hangarSame {
		return account, hangar, nil
	}
	if change == hangarOperated {
		account.Revision++
	}
	if _, err := transaction.Exec(`UPDATE accounts SET currency = ?, points = ?, revision = ? WHERE id = ?`,
		account.Currency, account.Points, account.Revision, accountID); err != nil {
		return nil, nil, err
	}
	if account.Currency != creditsBefore || account.Points != pointsBefore {
		if _, err := transaction.Exec(`INSERT INTO ledger (account_id, time, operation, credits, points, credits_after, points_after)
			VALUES (?, ?, ?, ?, ?, ?, ?)`, accountID, now, operation, account.Currency-creditsBefore, account.Points-pointsBefore,
			account.Currency, account.Points); err != nil {
			return nil, nil, err
		}
	}
	if err := saveHangar(transaction, accountID, hangar); err != nil {
		return nil, nil, err
	}
	if err := transaction.Commit(); err != nil {
		return nil, nil, fmt.Errorf("hangar of %d: %v", accountID, err)
	}
	return account, hangar, nil
}

type LedgerLine struct {
	Time         int64  `json:"time"`
	Operation    string `json:"operation"`
	Credits      int    `json:"credits"`
	Points       int    `json:"points"`
	CreditsAfter int    `json:"credits_after"`
	PointsAfter  int    `json:"points_after"`
}

// Ledger: the last lines of the ledger of an account, newest first
func (store *Store) Ledger(accountID int64, limit int) ([]LedgerLine, error) {
	rows, err := store.database.Query(`SELECT time, operation, credits, points, credits_after, points_after FROM ledger
		WHERE account_id = ? ORDER BY id DESC LIMIT ?`, accountID, limit)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	lines := []LedgerLine{}
	for rows.Next() {
		line := LedgerLine{}
		if err := rows.Scan(&line.Time, &line.Operation, &line.Credits, &line.Points, &line.CreditsAfter, &line.PointsAfter); err != nil {
			return nil, err
		}
		lines = append(lines, line)
	}
	return lines, rows.Err()
}
