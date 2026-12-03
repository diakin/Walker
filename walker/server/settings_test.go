// Tests of the settings file (go test).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"os"
	"path/filepath"
	"testing"
)

func TestInitSettings(test *testing.T) {
	path := filepath.Join(test.TempDir(), "walker-server.cfg")
	test.Setenv("WALKER_SMTP_HOST", "smtp.mail.ru")
	test.Setenv("WALKER_SMTP_USER", "game@mail.ru")
	test.Setenv("WALKER_SMTP_PASSWORD", "app pass word")
	test.Setenv("WALKER_SMTP_PORT", "")
	created, err := InitSettings(path)
	if err != nil || !created {
		test.Fatal(created, err)
	}
	settings, _, err := LoadSettings(path)
	if err != nil {
		test.Fatal(err)
	}
	if settings.Text("smtp_host", "") != "smtp.mail.ru" || settings.Text("smtp_user", "") != "game@mail.ru" ||
		settings.Text("smtp_password", "") != "app pass word" || settings.Number("smtp_port", 0) != 465 ||
		settings.Text("listen", "") != "127.0.0.1:8080" || settings.Number("dev_page", 0) != 1 {
		test.Fatalf("settings: %v", settings.values)
	}
	// an existing file is kept
	os.WriteFile(path, []byte("smtp_host other\r\n"), 0600)
	if created, err = InitSettings(path); err != nil || created {
		test.Fatal(created, err)
	}
	settings, _, _ = LoadSettings(path)
	if settings.Text("smtp_host", "") != "other" {
		test.Fatal("the file was overwritten")
	}
}
