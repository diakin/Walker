// Store: the SQLite base (one file, the pure Go driver modernc.org/sqlite - no
// separate database server). The schema grows by numbered steps (schemaSteps);
// the base keeps the number of the last step applied.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"database/sql"
	"fmt"

	_ "modernc.org/sqlite"
)

type Store struct {
	database *sql.DB
}

// schemaSteps: step N brings the base from version N to N + 1; never change a
// step that has been released, add a new one
var schemaSteps = []string{
	// 1: accounts (stage 2 fills them: e-mail login, nick, password hash, confirmation)
	`CREATE TABLE accounts (
		id INTEGER PRIMARY KEY,
		email TEXT NOT NULL UNIQUE COLLATE NOCASE,
		nick TEXT NOT NULL UNIQUE COLLATE NOCASE,
		password_hash TEXT NOT NULL,
		confirmed INTEGER NOT NULL DEFAULT 0,
		created INTEGER NOT NULL,
		last_login INTEGER NOT NULL DEFAULT 0,
		banned INTEGER NOT NULL DEFAULT 0,
		level INTEGER NOT NULL DEFAULT 1,
		xp INTEGER NOT NULL DEFAULT 0,
		currency INTEGER NOT NULL DEFAULT 0,
		points INTEGER NOT NULL DEFAULT 0,
		last_reward TEXT NOT NULL DEFAULT ''
	)`,
	// 2 (stage 2): e-mail codes (confirmation, password reset) and sessions
	`CREATE TABLE email_codes (
		id INTEGER PRIMARY KEY,
		account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
		purpose TEXT NOT NULL,
		code_hash TEXT NOT NULL,
		created INTEGER NOT NULL,
		expires INTEGER NOT NULL,
		attempts_left INTEGER NOT NULL
	);
	CREATE INDEX email_codes_account ON email_codes(account_id, purpose);
	CREATE TABLE sessions (
		token_hash TEXT PRIMARY KEY,
		account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
		created INTEGER NOT NULL,
		expires INTEGER NOT NULL,
		address TEXT NOT NULL DEFAULT ''
	);
	CREATE INDEX sessions_account ON sessions(account_id)`,
	// 3 (stage 4): the hangar - weapons in the order of their indices, robots of the bays
	// (place 0) and of the storage (place 1) in order, slots as weapon indices (-1 -
	// empty); the revision of the account grows with every operation of the hangar;
	// the ledger keeps every change of credits and points
	`ALTER TABLE accounts ADD COLUMN revision INTEGER NOT NULL DEFAULT 1;
	CREATE TABLE weapons (
		account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
		position INTEGER NOT NULL,
		type TEXT NOT NULL,
		level INTEGER NOT NULL,
		upgrading INTEGER NOT NULL,
		upgrade_end INTEGER NOT NULL,
		paid INTEGER NOT NULL,
		PRIMARY KEY (account_id, position)
	);
	CREATE TABLE robots (
		account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
		place INTEGER NOT NULL,
		position INTEGER NOT NULL,
		type TEXT NOT NULL,
		level INTEGER NOT NULL,
		upgrading INTEGER NOT NULL,
		upgrade_end INTEGER NOT NULL,
		slot0 INTEGER NOT NULL,
		slot1 INTEGER NOT NULL,
		slot2 INTEGER NOT NULL,
		paint INTEGER NOT NULL,
		color INTEGER NOT NULL,
		paid INTEGER NOT NULL,
		PRIMARY KEY (account_id, place, position)
	);
	CREATE TABLE ledger (
		id INTEGER PRIMARY KEY,
		account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
		time INTEGER NOT NULL,
		operation TEXT NOT NULL,
		credits INTEGER NOT NULL,
		points INTEGER NOT NULL,
		credits_after INTEGER NOT NULL,
		points_after INTEGER NOT NULL
	);
	CREATE INDEX ledger_account ON ledger(account_id, time)`,
	// 4 (04.12.2026, the control panel): the hours a pilot used the server, the visits of
	// players to the battle servers, the statistics of every minute (30 days)
	`CREATE TABLE activity_hours (
		account_id INTEGER NOT NULL,
		hour INTEGER NOT NULL,
		PRIMARY KEY (account_id, hour)
	);
	CREATE INDEX activity_hour ON activity_hours(hour);
	CREATE TABLE game_visits (
		id INTEGER PRIMARY KEY,
		server TEXT NOT NULL,
		name TEXT NOT NULL,
		first_seen INTEGER NOT NULL,
		last_seen INTEGER NOT NULL
	);
	CREATE INDEX game_visits_seen ON game_visits(last_seen);
	CREATE TABLE stats_minutes (
		time INTEGER PRIMARY KEY,
		accounts INTEGER NOT NULL,
		players INTEGER NOT NULL,
		http_in INTEGER NOT NULL,
		http_out INTEGER NOT NULL,
		game_in INTEGER NOT NULL,
		game_out INTEGER NOT NULL
	)`,
}

func OpenStore(path string) (*Store, error) {
	// WAL: reading does not wait for writing; busy_timeout: a short wait instead of an error
	database, err := sql.Open("sqlite", "file:"+path+"?_pragma=journal_mode(WAL)&_pragma=busy_timeout(5000)&_pragma=foreign_keys(1)")
	if err != nil {
		return nil, err
	}
	database.SetMaxOpenConns(1) // SQLite writes one at a time; one connection keeps the order simple
	store := &Store{database: database}
	if err := store.migrate(); err != nil {
		database.Close()
		return nil, err
	}
	return store, nil
}

func (store *Store) Close() error {
	return store.database.Close()
}

func (store *Store) migrate() error {
	if _, err := store.database.Exec(`CREATE TABLE IF NOT EXISTS schema_version (version INTEGER NOT NULL)`); err != nil {
		return err
	}
	version := 0
	row := store.database.QueryRow(`SELECT version FROM schema_version`)
	if err := row.Scan(&version); err == sql.ErrNoRows {
		if _, err := store.database.Exec(`INSERT INTO schema_version (version) VALUES (0)`); err != nil {
			return err
		}
	} else if err != nil {
		return err
	}
	for version < len(schemaSteps) {
		transaction, err := store.database.Begin()
		if err != nil {
			return err
		}
		if _, err := transaction.Exec(schemaSteps[version]); err != nil {
			transaction.Rollback()
			return fmt.Errorf("schema step %d: %v", version+1, err)
		}
		if _, err := transaction.Exec(`UPDATE schema_version SET version = ?`, version+1); err != nil {
			transaction.Rollback()
			return err
		}
		if err := transaction.Commit(); err != nil {
			return err
		}
		version++
	}
	return nil
}

func (store *Store) CountAccounts() (int, error) {
	count := 0
	err := store.database.QueryRow(`SELECT COUNT(*) FROM accounts`).Scan(&count)
	return count, err
}
