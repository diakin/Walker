// Store: accounts, e-mail codes and sessions (stage 2, 03.12.2026). Codes and
// session tokens are kept as SHA-256 hashes; passwords as bcrypt hashes (auth.go).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"errors"
	"time"
)

type Account struct {
	ID           int64  `json:"-"`
	Email        string `json:"email"`
	Nick         string `json:"nick"`
	PasswordHash string `json:"-"`
	Confirmed    bool   `json:"confirmed"`
	Created      int64  `json:"created"`
	LastLogin    int64  `json:"last_login"`
	Banned       bool   `json:"-"`
	Level        int    `json:"level"`
	XP           int    `json:"xp"`
	Currency     int    `json:"currency"`
	Points       int    `json:"points"`
	LastReward   string `json:"last_reward"`
	Revision     int64  `json:"revision"` // grows with every operation of the hangar (stage 4)
}

var errNotFound = errors.New("not found")

func hashSecret(secret string) string {
	digest := sha256.Sum256([]byte(secret))
	return hex.EncodeToString(digest[:])
}

const accountColumns = `id, email, nick, password_hash, confirmed, created, last_login, banned, level, xp, currency, points, last_reward, revision`

func scanAccount(row interface{ Scan(...interface{}) error }) (*Account, error) {
	account := &Account{}
	err := row.Scan(&account.ID, &account.Email, &account.Nick, &account.PasswordHash, &account.Confirmed,
		&account.Created, &account.LastLogin, &account.Banned, &account.Level, &account.XP,
		&account.Currency, &account.Points, &account.LastReward, &account.Revision)
	if err == sql.ErrNoRows {
		return nil, errNotFound
	}
	return account, err
}

func (store *Store) AccountByEmail(email string) (*Account, error) {
	return scanAccount(store.database.QueryRow(`SELECT `+accountColumns+` FROM accounts WHERE email = ?`, email))
}

func (store *Store) AccountByID(accountID int64) (*Account, error) {
	return scanAccount(store.database.QueryRow(`SELECT `+accountColumns+` FROM accounts WHERE id = ?`, accountID))
}

// NickTaken: by another account (excludeID - the account being registered again)
func (store *Store) NickTaken(nick string, excludeID int64) (bool, error) {
	count := 0
	err := store.database.QueryRow(`SELECT COUNT(*) FROM accounts WHERE nick = ? AND id <> ?`, nick, excludeID).Scan(&count)
	return count > 0, err
}

// CreateAccount: a new unconfirmed account; an unconfirmed one with the same e-mail is replaced
func (store *Store) CreateAccount(email, nick, passwordHash string, now time.Time) (int64, error) {
	if _, err := store.database.Exec(`DELETE FROM accounts WHERE email = ? AND confirmed = 0`, email); err != nil {
		return 0, err
	}
	result, err := store.database.Exec(`INSERT INTO accounts (email, nick, password_hash, created) VALUES (?, ?, ?, ?)`,
		email, nick, passwordHash, now.Unix())
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}

// ConfirmAccount: confirmed, and the starting set of a new pilot (now - only the credits;
// the starting K7 comes with the hangar tables, stage 4)
func (store *Store) ConfirmAccount(accountID int64, startCurrency int) error {
	_, err := store.database.Exec(`UPDATE accounts SET confirmed = 1, currency = ? WHERE id = ? AND confirmed = 0`, startCurrency, accountID)
	return err
}

func (store *Store) SetPassword(accountID int64, passwordHash string) error {
	_, err := store.database.Exec(`UPDATE accounts SET password_hash = ? WHERE id = ?`, passwordHash, accountID)
	return err
}

func (store *Store) TouchLogin(accountID int64, now time.Time) error {
	_, err := store.database.Exec(`UPDATE accounts SET last_login = ? WHERE id = ?`, now.Unix(), accountID)
	return err
}

// --- e-mail codes ---

// SaveCode: the new code of this purpose replaces the earlier ones
func (store *Store) SaveCode(accountID int64, purpose, code string, now time.Time, lifetime time.Duration, attempts int) error {
	transaction, err := store.database.Begin()
	if err != nil {
		return err
	}
	defer transaction.Rollback()
	if _, err := transaction.Exec(`DELETE FROM email_codes WHERE account_id = ? AND purpose = ?`, accountID, purpose); err != nil {
		return err
	}
	if _, err := transaction.Exec(`INSERT INTO email_codes (account_id, purpose, code_hash, created, expires, attempts_left) VALUES (?, ?, ?, ?, ?, ?)`,
		accountID, purpose, hashSecret(purpose+":"+code), now.Unix(), now.Add(lifetime).Unix(), attempts); err != nil {
		return err
	}
	return transaction.Commit()
}

// LastCodeTime: when the last code of the purpose was made (a resend not more often than a minute)
func (store *Store) LastCodeTime(accountID int64, purpose string) (time.Time, error) {
	var created sql.NullInt64
	err := store.database.QueryRow(`SELECT MAX(created) FROM email_codes WHERE account_id = ? AND purpose = ?`, accountID, purpose).Scan(&created)
	if err != nil || !created.Valid {
		return time.Time{}, err
	}
	return time.Unix(created.Int64, 0), nil
}

type codeCheck int

const (
	codeOK codeCheck = iota
	codeWrong
	codeExpired
	codeNoAttempts
	codeMissing
)

// CheckCode: a right code is used up; a wrong one takes an attempt
func (store *Store) CheckCode(accountID int64, purpose, code string, now time.Time) (codeCheck, error) {
	var codeID, expires int64
	var codeHash string
	var attemptsLeft int
	err := store.database.QueryRow(`SELECT id, code_hash, expires, attempts_left FROM email_codes WHERE account_id = ? AND purpose = ?`,
		accountID, purpose).Scan(&codeID, &codeHash, &expires, &attemptsLeft)
	if err == sql.ErrNoRows {
		return codeMissing, nil
	}
	if err != nil {
		return codeMissing, err
	}
	if now.Unix() > expires {
		return codeExpired, nil
	}
	if attemptsLeft <= 0 {
		return codeNoAttempts, nil
	}
	if hashSecret(purpose+":"+code) != codeHash {
		_, err := store.database.Exec(`UPDATE email_codes SET attempts_left = attempts_left - 1 WHERE id = ?`, codeID)
		return codeWrong, err
	}
	_, err = store.database.Exec(`DELETE FROM email_codes WHERE id = ?`, codeID)
	return codeOK, err
}

// --- sessions ---

func (store *Store) CreateSession(accountID int64, token, address string, now time.Time, lifetime time.Duration) error {
	_, err := store.database.Exec(`INSERT INTO sessions (token_hash, account_id, created, expires, address) VALUES (?, ?, ?, ?, ?)`,
		hashSecret(token), accountID, now.Unix(), now.Add(lifetime).Unix(), address)
	return err
}

func (store *Store) SessionAccount(token string, now time.Time) (int64, error) {
	var accountID int64
	err := store.database.QueryRow(`SELECT account_id FROM sessions WHERE token_hash = ? AND expires > ?`, hashSecret(token), now.Unix()).Scan(&accountID)
	if err == sql.ErrNoRows {
		return 0, errNotFound
	}
	return accountID, err
}

func (store *Store) DeleteSession(token string) error {
	_, err := store.database.Exec(`DELETE FROM sessions WHERE token_hash = ?`, hashSecret(token))
	return err
}

func (store *Store) DeleteSessions(accountID int64) error {
	_, err := store.database.Exec(`DELETE FROM sessions WHERE account_id = ?`, accountID)
	return err
}

// Cleanup: expired sessions and codes, unconfirmed accounts older than a day
func (store *Store) Cleanup(now time.Time) error {
	if _, err := store.database.Exec(`DELETE FROM sessions WHERE expires <= ?`, now.Unix()); err != nil {
		return err
	}
	if _, err := store.database.Exec(`DELETE FROM email_codes WHERE expires <= ?`, now.Add(-time.Hour).Unix()); err != nil {
		return err
	}
	_, err := store.database.Exec(`DELETE FROM accounts WHERE confirmed = 0 AND created <= ?`, now.Add(-24*time.Hour).Unix())
	return err
}
