// Tests of registration, confirmation, login and password reset (go test).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"bytes"
	"encoding/json"
	"io"
	"log"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"
)

// fakeMailer keeps the letters instead of sending them
type fakeMailer struct {
	letters []string
	fail    bool
}

func (mailer *fakeMailer) Send(recipient, subject, body string) error {
	if mailer.fail {
		return io.ErrUnexpectedEOF
	}
	mailer.letters = append(mailer.letters, recipient+"\n"+subject+"\n"+body)
	return nil
}

var codePattern = regexp.MustCompile(`\b\d{6}\b`)

func (mailer *fakeMailer) lastCode(test *testing.T) string {
	if len(mailer.letters) == 0 {
		test.Fatal("no letters")
	}
	return codePattern.FindString(mailer.letters[len(mailer.letters)-1])
}

type testServer struct {
	server *httptest.Server
	mailer *fakeMailer
	clock  time.Time
	auth   *authService
	hangar *hangarService
}

func newTestServer(test *testing.T) *testServer {
	log.SetOutput(io.Discard)
	store, err := OpenStore(filepath.Join(test.TempDir(), "test.db"))
	if err != nil {
		test.Fatal(err)
	}
	test.Cleanup(func() { store.Close() })
	harness := &testServer{mailer: &fakeMailer{}, clock: time.Date(2026, 12, 3, 12, 0, 0, 0, time.UTC)}
	harness.auth = &authService{store: store, mailer: harness.mailer, now: func() time.Time { return harness.clock }, limits: newRateLimits()}
	mux := http.NewServeMux()
	harness.auth.register(mux)
	catalog, err := LoadCatalog()
	if err != nil {
		test.Fatal(err)
	}
	harness.hangar = &hangarService{auth: harness.auth, catalog: catalog}
	harness.hangar.register(mux)
	harness.server = httptest.NewServer(mux)
	test.Cleanup(harness.server.Close)
	return harness
}

func (harness *testServer) call(test *testing.T, method, path, token string, body interface{}) (int, map[string]interface{}) {
	var reader io.Reader
	if body != nil {
		encoded, _ := json.Marshal(body)
		reader = bytes.NewReader(encoded)
	}
	request, _ := http.NewRequest(method, harness.server.URL+path, reader)
	if token != "" {
		request.Header.Set("Authorization", "Bearer "+token)
	}
	response, err := http.DefaultClient.Do(request)
	if err != nil {
		test.Fatal(err)
	}
	defer response.Body.Close()
	answer := map[string]interface{}{}
	json.NewDecoder(response.Body).Decode(&answer)
	return response.StatusCode, answer
}

func expect(test *testing.T, status int, answer map[string]interface{}, wantStatus int, wantError string) {
	test.Helper()
	if status != wantStatus || (wantError != "" && answer["error"] != wantError) {
		test.Fatalf("want %d %q, got %d %v", wantStatus, wantError, status, answer)
	}
}

func registerAndConfirm(test *testing.T, harness *testServer, email, nick, password string) string {
	status, answer := harness.call(test, "POST", "/auth/register", "", map[string]string{"email": email, "nick": nick, "password": password})
	expect(test, status, answer, 200, "")
	status, answer = harness.call(test, "POST", "/auth/confirm", "", map[string]string{"email": email, "code": harness.mailer.lastCode(test)})
	expect(test, status, answer, 200, "")
	return answer["token"].(string)
}

func TestRegisterConfirmLogin(test *testing.T) {
	harness := newTestServer(test)
	status, answer := harness.call(test, "POST", "/auth/register", "", map[string]string{"email": "Pilot@Example.com", "nick": "sHell", "password": "secret123"})
	expect(test, status, answer, 200, "")
	if !strings.Contains(harness.mailer.letters[0], "pilot@example.com") || !strings.Contains(harness.mailer.letters[0], "sHell") {
		test.Fatalf("letter: %s", harness.mailer.letters[0])
	}
	// not confirmed yet: no login
	status, answer = harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "pilot@example.com", "password": "secret123"})
	expect(test, status, answer, 403, "not_confirmed")
	// a wrong code takes an attempt
	status, answer = harness.call(test, "POST", "/auth/confirm", "", map[string]string{"email": "pilot@example.com", "code": "000000x"})
	expect(test, status, answer, 400, "bad_code")
	status, answer = harness.call(test, "POST", "/auth/confirm", "", map[string]string{"email": "pilot@example.com", "code": harness.mailer.lastCode(test)})
	expect(test, status, answer, 200, "")
	account := answer["account"].(map[string]interface{})
	if account["nick"] != "sHell" || account["currency"].(float64) != startCurrency || account["confirmed"] != true {
		test.Fatalf("account: %v", account)
	}
	token := answer["token"].(string)
	status, answer = harness.call(test, "GET", "/account", token, nil)
	expect(test, status, answer, 200, "")
	// login, a wrong password
	status, answer = harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "PILOT@example.com", "password": "secret123"})
	expect(test, status, answer, 200, "")
	status, answer = harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "pilot@example.com", "password": "wrong-one"})
	expect(test, status, answer, 401, "bad_login")
	// logout ends the session
	status, answer = harness.call(test, "POST", "/auth/logout", token, nil)
	expect(test, status, answer, 200, "")
	status, answer = harness.call(test, "GET", "/account", token, nil)
	expect(test, status, answer, 401, "unauthorized")
}

func TestRegisterChecks(test *testing.T) {
	harness := newTestServer(test)
	cases := []struct {
		email, nick, password, wantError string
	}{
		{"not-an-email", "pilot", "secret123", "bad_email"},
		{"a@b.c", "ab", "secret123", "bad_nick"},
		{"a@b.c", "пилот", "secret123", "bad_nick"},
		{"a@b.c", "pilot", "short", "weak_password"},
	}
	for _, item := range cases {
		status, answer := harness.call(test, "POST", "/auth/register", "", map[string]string{"email": item.email, "nick": item.nick, "password": item.password})
		expect(test, status, answer, 400, item.wantError)
	}
	registerAndConfirm(test, harness, "one@example.com", "Falcon", "secret123")
	status, answer := harness.call(test, "POST", "/auth/register", "", map[string]string{"email": "ONE@example.com", "nick": "Other", "password": "secret123"})
	expect(test, status, answer, 409, "email_taken")
	status, answer = harness.call(test, "POST", "/auth/register", "", map[string]string{"email": "two@example.com", "nick": "falcon", "password": "secret123"})
	expect(test, status, answer, 409, "nick_taken")
	// registering again before confirming replaces the first try (the nick may change)
	harness.call(test, "POST", "/auth/register", "", map[string]string{"email": "three@example.com", "nick": "Eagle", "password": "secret123"})
	harness.clock = harness.clock.Add(2 * time.Minute)
	status, answer = harness.call(test, "POST", "/auth/register", "", map[string]string{"email": "three@example.com", "nick": "Hawk", "password": "secret123"})
	expect(test, status, answer, 200, "")
	status, answer = harness.call(test, "POST", "/auth/confirm", "", map[string]string{"email": "three@example.com", "code": harness.mailer.lastCode(test)})
	expect(test, status, answer, 200, "")
	if answer["account"].(map[string]interface{})["nick"] != "Hawk" {
		test.Fatalf("account: %v", answer)
	}
}

func TestCodeLimits(test *testing.T) {
	harness := newTestServer(test)
	harness.call(test, "POST", "/auth/register", "", map[string]string{"email": "pilot@example.com", "nick": "Pilot", "password": "secret123"})
	// resend not more often than a minute
	status, answer := harness.call(test, "POST", "/auth/resend", "", map[string]string{"email": "pilot@example.com"})
	expect(test, status, answer, 429, "too_soon")
	harness.clock = harness.clock.Add(61 * time.Second)
	status, answer = harness.call(test, "POST", "/auth/resend", "", map[string]string{"email": "pilot@example.com"})
	expect(test, status, answer, 200, "")
	// 5 wrong codes, then even the right one is refused
	right := harness.mailer.lastCode(test)
	for attempt := 0; attempt < codeAttempts; attempt++ {
		status, answer = harness.call(test, "POST", "/auth/confirm", "", map[string]string{"email": "pilot@example.com", "code": "999999"})
		expect(test, status, answer, 400, "bad_code")
	}
	status, answer = harness.call(test, "POST", "/auth/confirm", "", map[string]string{"email": "pilot@example.com", "code": right})
	expect(test, status, answer, 429, "too_many")
	// an expired code
	harness.clock = harness.clock.Add(61 * time.Second)
	harness.call(test, "POST", "/auth/resend", "", map[string]string{"email": "pilot@example.com"})
	right = harness.mailer.lastCode(test)
	harness.clock = harness.clock.Add(codeLifetime + time.Second)
	status, answer = harness.call(test, "POST", "/auth/confirm", "", map[string]string{"email": "pilot@example.com", "code": right})
	expect(test, status, answer, 400, "code_expired")
	// not more than 5 letters an hour to one address (3 sent so far)
	for letter := 0; letter < 2; letter++ {
		harness.clock = harness.clock.Add(61 * time.Second)
		status, answer = harness.call(test, "POST", "/auth/resend", "", map[string]string{"email": "pilot@example.com"})
		expect(test, status, answer, 200, "")
	}
	harness.clock = harness.clock.Add(61 * time.Second)
	status, answer = harness.call(test, "POST", "/auth/resend", "", map[string]string{"email": "pilot@example.com"})
	expect(test, status, answer, 429, "too_many")
}

func TestLoginFailuresLimit(test *testing.T) {
	harness := newTestServer(test)
	registerAndConfirm(test, harness, "pilot@example.com", "Pilot", "secret123")
	for attempt := 0; attempt < loginFailures; attempt++ {
		status, answer := harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "pilot@example.com", "password": "wrong-one"})
		expect(test, status, answer, 401, "bad_login")
	}
	status, answer := harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "pilot@example.com", "password": "secret123"})
	expect(test, status, answer, 429, "too_many")
	harness.clock = harness.clock.Add(loginWindow + time.Second)
	status, answer = harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "pilot@example.com", "password": "secret123"})
	expect(test, status, answer, 200, "")
}

func TestPasswordReset(test *testing.T) {
	harness := newTestServer(test)
	oldToken := registerAndConfirm(test, harness, "pilot@example.com", "Pilot", "secret123")
	// an unknown address gets the same answer and no letter
	letters := len(harness.mailer.letters)
	status, answer := harness.call(test, "POST", "/auth/reset_request", "", map[string]string{"email": "nobody@example.com"})
	expect(test, status, answer, 200, "")
	if len(harness.mailer.letters) != letters {
		test.Fatal("a letter to an unknown address")
	}
	status, answer = harness.call(test, "POST", "/auth/reset_request", "", map[string]string{"email": "pilot@example.com"})
	expect(test, status, answer, 200, "")
	code := harness.mailer.lastCode(test)
	status, answer = harness.call(test, "POST", "/auth/reset", "", map[string]string{"email": "pilot@example.com", "code": code, "password": "brand-new-1"})
	expect(test, status, answer, 200, "")
	// the old session is closed, the old password does not work, the new one does
	status, answer = harness.call(test, "GET", "/account", oldToken, nil)
	expect(test, status, answer, 401, "unauthorized")
	status, answer = harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "pilot@example.com", "password": "secret123"})
	expect(test, status, answer, 401, "bad_login")
	status, answer = harness.call(test, "POST", "/auth/login", "", map[string]string{"email": "pilot@example.com", "password": "brand-new-1"})
	expect(test, status, answer, 200, "")
	// the code is used up
	status, answer = harness.call(test, "POST", "/auth/reset", "", map[string]string{"email": "pilot@example.com", "code": code, "password": "another-1"})
	expect(test, status, answer, 400, "no_code")
}

func TestMailFailureAndCleanup(test *testing.T) {
	harness := newTestServer(test)
	harness.mailer.fail = true
	status, answer := harness.call(test, "POST", "/auth/register", "", map[string]string{"email": "pilot@example.com", "nick": "Pilot", "password": "secret123"})
	expect(test, status, answer, 502, "mail_failed")
	// the account waits for a resend; a day later unconfirmed accounts are removed
	harness.mailer.fail = false
	harness.clock = harness.clock.Add(61 * time.Second)
	status, answer = harness.call(test, "POST", "/auth/resend", "", map[string]string{"email": "pilot@example.com"})
	expect(test, status, answer, 200, "")
	if err := harness.auth.store.Cleanup(harness.clock.Add(25 * time.Hour)); err != nil {
		test.Fatal(err)
	}
	status, answer = harness.call(test, "POST", "/auth/resend", "", map[string]string{"email": "pilot@example.com"})
	expect(test, status, answer, 404, "no_account")
}
