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
