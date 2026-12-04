// Store: the statistics of the control panel (04.12.2026) - the hours a pilot used the
// server, the visits to the battle servers, the minutes of the statistics.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import "time"

// MarkActivity: the pilot used the server in this hour
func (store *Store) MarkActivity(accountID int64, hour int64) error {
	_, err := store.database.Exec(`INSERT OR IGNORE INTO activity_hours (account_id, hour) VALUES (?, ?)`, accountID, hour)
	return err
}

// StartVisit, ContinueVisit: a player on a battle server
func (store *Store) StartVisit(server, name string, now int64) (int64, error) {
	result, err := store.database.Exec(`INSERT INTO game_visits (server, name, first_seen, last_seen) VALUES (?, ?, ?, ?)`,
		server, name, now, now)
	if err != nil {
		return 0, err
	}
	return result.LastInsertId()
}

func (store *Store) ContinueVisit(visitID, now int64) error {
	_, err := store.database.Exec(`UPDATE game_visits SET last_seen = ? WHERE id = ?`, now, visitID)
	return err
}

// statsMinute: one minute of the statistics; counts are the highest of the minute, traffic is
// bytes of the minute
type statsMinute struct {
	Time     int64
	Accounts int
	Players  int
	HTTPIn   int64
	HTTPOut  int64
	GameIn   int64
	GameOut  int64
}

func (store *Store) SaveMinute(minute statsMinute) error {
	_, err := store.database.Exec(`INSERT OR REPLACE INTO stats_minutes (time, accounts, players, http_in, http_out, game_in, game_out)
		VALUES (?, ?, ?, ?, ?, ?, ?)`, minute.Time, minute.Accounts, minute.Players, minute.HTTPIn, minute.HTTPOut, minute.GameIn, minute.GameOut)
	return err
}

// Minutes: the minutes from the time on, in order
func (store *Store) Minutes(from int64) ([]statsMinute, error) {
	rows, err := store.database.Query(`SELECT time, accounts, players, http_in, http_out, game_in, game_out FROM stats_minutes
		WHERE time >= ? ORDER BY time`, from)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	minutes := []statsMinute{}
	for rows.Next() {
		minute := statsMinute{}
		if err := rows.Scan(&minute.Time, &minute.Accounts, &minute.Players, &minute.HTTPIn, &minute.HTTPOut, &minute.GameIn, &minute.GameOut); err != nil {
			return nil, err
		}
		minutes = append(minutes, minute)
	}
	return minutes, rows.Err()
}

// periodStats: the numbers of a period for the panel
type periodStats struct {
	Pilots        int   // pilots who used the account server
	Players       int   // different names on the battle servers (people, not bots)
	Registrations int   // confirmed accounts created in the period
	PeakAccounts  int   // the most pilots online at once
	PeakPlayers   int   // the most players in battles at once
	HTTPBytes     int64 // the traffic of the account server (HTTP and the master)
	GameBytes     int64 // the traffic of the watched battle servers
}

func (store *Store) PeriodStats(from time.Time) (periodStats, error) {
	stats := periodStats{}
	start := from.Unix()
	err := store.database.QueryRow(`SELECT COUNT(DISTINCT account_id) FROM activity_hours WHERE hour >= ?`, start/3600).Scan(&stats.Pilots)
	if err == nil {
		err = store.database.QueryRow(`SELECT COUNT(DISTINCT name) FROM game_visits WHERE last_seen >= ?`, start).Scan(&stats.Players)
	}
	if err == nil {
		err = store.database.QueryRow(`SELECT COUNT(*) FROM accounts WHERE confirmed = 1 AND created >= ?`, start).Scan(&stats.Registrations)
	}
	if err == nil {
		err = store.database.QueryRow(`SELECT COALESCE(MAX(accounts), 0), COALESCE(MAX(players), 0),
			COALESCE(SUM(http_in + http_out), 0), COALESCE(SUM(game_in + game_out), 0) FROM stats_minutes WHERE time >= ?`, start).
			Scan(&stats.PeakAccounts, &stats.PeakPlayers, &stats.HTTPBytes, &stats.GameBytes)
	}
	return stats, err
}

// CleanupStats: the minutes and the visits older than 30 days, the activity older than 90
func (store *Store) CleanupStats(now time.Time) error {
	month := now.Add(-30 * 24 * time.Hour).Unix()
	if _, err := store.database.Exec(`DELETE FROM stats_minutes WHERE time < ?`, month); err != nil {
		return err
	}
	if _, err := store.database.Exec(`DELETE FROM game_visits WHERE last_seen < ?`, month); err != nil {
		return err
	}
	_, err := store.database.Exec(`DELETE FROM activity_hours WHERE hour < ?`, now.Add(-90*24*time.Hour).Unix()/3600)
	return err
}
