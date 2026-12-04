// Settings: walker-server.cfg, lines "key value" ("#" - a comment), like the
// configs of the game. A missing file is created with the defaults and comments.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"bufio"
	"os"
	"path/filepath"
	"strconv"
	"strings"
)

type Settings struct {
	values map[string]string
}

const defaultSettings = `# WALKER account server settings ("key value", "#" - a comment)

# address and port of the service: 127.0.0.1 - this computer only,
# 0.0.0.0 - also other computers of the home network
listen 127.0.0.1:8080

# database file (next to the program if the path is not full)
database walker.db

# mail for the registration codes: a mailbox of a mail service and its
# "application password" (made in the settings of the mailbox, not the password
# of the mailbox itself)
#   smtp.yandex.ru 465, smtp.mail.ru 465, smtp.gmail.com 465 (or 587)
smtp_host smtp.yandex.ru
smtp_port 465
# ssl (port 465), starttls (port 587), none (a local test server only)
smtp_security ssl
smtp_user
smtp_password
# the sender, e.g. "WALKER <walker.game@yandex.ru>"; empty - smtp_user
smtp_from

# 1 - the codes of the letters also go to the log (testing without mail; keep 0
# when real players register)
mail_log_codes 0

# 1 - the test page /dev (forms for registration, code, login, password reset in a
# browser); 0 on a server open to the internet
dev_page 1

# 1 - robots of the shop cost nothing (as ui_shopFree 1 of the game now); 0 - the
# prices of the catalog. Weapons always cost their price
shop_free 1

# the master of WALKER servers (UDP; the game: cl_master, a server: sv_master1); off - none.
# 127.0.0.1:27950 - for servers and players of this computer; 0.0.0.0:27950 - for all
# (open UDP 27950 in the firewall)
master_listen 127.0.0.1:27950

# the control panel (walker-panel.exe, http://127.0.0.1:8080/panel) watches the battle
# servers of the master list; more addresses (host:port, separated by commas) - here
monitor_servers
`

// installerKeys: the settings the installer passes in the environment
// (WALKER_SMTP_HOST ...): the password does not show in the command line
var installerKeys = []string{"smtp_host", "smtp_port", "smtp_security", "smtp_user", "smtp_password", "smtp_from"}

// writeDefaultSettings: the defaults with the given values put into their lines
func writeDefaultSettings(path string, values map[string]string) error {
	lines := strings.Split(defaultSettings, "\n")
	for index, line := range lines {
		key, _, _ := strings.Cut(line, " ")
		if value, found := values[key]; found && value != "" && !strings.HasPrefix(line, "#") {
			lines[index] = key + " " + value
		}
	}
	return os.WriteFile(path, []byte(strings.Join(lines, "\r\n")), 0600)
}

// InitSettings (-initconfig, the installer): writes the settings file from the defaults
// and the WALKER_SMTP_* variables of the environment; an existing file is kept
func InitSettings(path string) (bool, error) {
	if _, err := os.Stat(path); err == nil {
		return false, nil
	}
	values := map[string]string{}
	for _, key := range installerKeys {
		values[key] = strings.TrimSpace(os.Getenv("WALKER_" + strings.ToUpper(key)))
	}
	return true, writeDefaultSettings(path, values)
}

// LoadSettings reads the file; created is true when it did not exist and was written
func LoadSettings(path string) (*Settings, bool, error) {
	created := false
	if _, err := os.Stat(path); os.IsNotExist(err) {
		if err := writeDefaultSettings(path, nil); err != nil {
			return nil, false, err
		}
		created = true
	}
	file, err := os.Open(path)
	if err != nil {
		return nil, false, err
	}
	defer file.Close()
	settings := &Settings{values: map[string]string{}}
	scanner := bufio.NewScanner(file)
	for scanner.Scan() {
		line := strings.TrimSpace(scanner.Text())
		if line == "" || strings.HasPrefix(line, "#") {
			continue
		}
		key, value, _ := strings.Cut(line, " ")
		value = strings.TrimSpace(value)
		if len(value) >= 2 && strings.HasPrefix(value, "\"") && strings.HasSuffix(value, "\"") {
			value = value[1 : len(value)-1]
		}
		settings.values[strings.ToLower(key)] = value
	}
	return settings, created, scanner.Err()
}

func (settings *Settings) Text(key, fallback string) string {
	if value, found := settings.values[key]; found && value != "" {
		return value
	}
	return fallback
}

func (settings *Settings) Number(key string, fallback int) int {
	if number, err := strconv.Atoi(settings.values[key]); err == nil {
		return number
	}
	return fallback
}

// Path: a file setting; a relative path is taken next to the program
func (settings *Settings) Path(baseDir, key, fallback string) string {
	path := settings.Text(key, fallback)
	if filepath.IsAbs(path) {
		return path
	}
	return filepath.Join(baseDir, path)
}
