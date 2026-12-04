// Registration, e-mail confirmation, login, password reset (stage 2, 03.12.2026).
//
//	POST /auth/register       {email, nick, password}  -> letter with a 6-digit code
//	POST /auth/confirm        {email, code}            -> {token, account}
//	POST /auth/resend         {email}                  -> a new code
//	POST /auth/login          {email, password}        -> {token, account}
//	POST /auth/logout         (Authorization: Bearer <token>)
//	POST /auth/reset_request  {email}                  -> letter with a code (the same answer for any address)
//	POST /auth/reset          {email, code, password}  -> {token, account}, other sessions closed
//	GET  /account             (Authorization: Bearer <token>) -> {account}
//
// Errors: HTTP status and {"error": <word>, "message": <text>}. The password comes
// as it is (over HTTPS on the internet) and is kept as a bcrypt hash; codes and
// tokens - as SHA-256 hashes. Plan: walker/docs/account_server_plan.md, section 4.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"math/big"
	"net"
	"net/http"
	"net/mail"
	"strings"
	"sync"
	"time"

	"golang.org/x/crypto/bcrypt"
)

const (
	startCurrency   = 1500 // as a new local account (ui_account.c, START_CURRENCY)
	codeLifetime    = 15 * time.Minute
	codeAttempts    = 5
	resendInterval  = time.Minute
	lettersPerHour  = 5
	sessionLifetime = 30 * 24 * time.Hour
	loginFailures   = 10 // failed logins from one address in loginWindow
	loginWindow     = 15 * time.Minute
	passwordMinimum = 8
	passwordMaximum = 72 // bcrypt uses the first 72 bytes
	nickMinimum     = 3
	nickMaximum     = 16
	purposeConfirm  = "confirm"
	purposeReset    = "reset"
)

// LetterSender: the Mailer, or a stand-in in the tests
type LetterSender interface {
	Send(recipient, subject, body string) error
}

type authService struct {
	activity func(accountID int64) // a request with a session (stats.go), may be nil
	store    *Store
	mailer   LetterSender
	logCodes bool // mail_log_codes 1: codes also go to the log (testing without mail)
	now      func() time.Time
	limits   *rateLimits
}

type authError struct {
	status  int
	word    string
	message string
}

func (failure *authError) Error() string { return failure.message }

func newAuthError(status int, word, message string) *authError {
	return &authError{status: status, word: word, message: message}
}

// --- limits kept in memory (reset when the service restarts) ---

type rateLimits struct {
	mutex   sync.Mutex
	entries map[string][]time.Time
}

func newRateLimits() *rateLimits {
	return &rateLimits{entries: map[string][]time.Time{}}
}

// allow: fewer than maximum events with this key in the window; records the event when allowed
func (limits *rateLimits) allow(key string, maximum int, window time.Duration, now time.Time, record bool) bool {
	limits.mutex.Lock()
	defer limits.mutex.Unlock()
	recent := limits.entries[key][:0]
	for _, moment := range limits.entries[key] {
		if now.Sub(moment) < window {
			recent = append(recent, moment)
		}
	}
	limits.entries[key] = recent
	if len(recent) >= maximum {
		return false
	}
	if record {
		limits.entries[key] = append(recent, now)
	}
	return true
}

func (limits *rateLimits) record(key string, now time.Time) {
	limits.mutex.Lock()
	limits.entries[key] = append(limits.entries[key], now)
	limits.mutex.Unlock()
}

// --- routes ---

func (service *authService) register(mux *http.ServeMux) {
	mux.HandleFunc("/auth/register", service.post(service.handleRegister))
	mux.HandleFunc("/auth/confirm", service.post(service.handleConfirm))
	mux.HandleFunc("/auth/resend", service.post(service.handleResend))
	mux.HandleFunc("/auth/login", service.post(service.handleLogin))
	mux.HandleFunc("/auth/logout", service.post(service.handleLogout))
	mux.HandleFunc("/auth/reset_request", service.post(service.handleResetRequest))
	mux.HandleFunc("/auth/reset", service.post(service.handleReset))
	mux.HandleFunc("/account", service.handleAccount)
}

type authRequest struct {
	Email    string `json:"email"`
	Nick     string `json:"nick"`
	Password string `json:"password"`
	Code     string `json:"code"`
}

type handlerFunc func(request *http.Request, input *authRequest) (interface{}, error)

// post: POST with a JSON body of at most 4 KB; the answer or the error as JSON
func (service *authService) post(handler handlerFunc) http.HandlerFunc {
	return func(writer http.ResponseWriter, request *http.Request) {
		if request.Method != http.MethodPost {
			writeError(writer, newAuthError(http.StatusMethodNotAllowed, "method", "POST only"))
			return
		}
		input := &authRequest{}
		decoder := json.NewDecoder(http.MaxBytesReader(writer, request.Body, 4096))
		if err := decoder.Decode(input); err != nil && err != io.EOF {
			writeError(writer, newAuthError(http.StatusBadRequest, "bad_request", "the body must be JSON"))
			return
		}
		input.Email = strings.TrimSpace(input.Email)
		input.Nick = strings.TrimSpace(input.Nick)
		input.Code = strings.TrimSpace(input.Code)
		answer, err := handler(request, input)
		if err != nil {
			writeError(writer, err)
			return
		}
		writeJSON(writer, http.StatusOK, answer)
	}
}

func writeError(writer http.ResponseWriter, err error) {
	failure, known := err.(*authError)
	if !known {
		log.Printf("error: %v", err)
		failure = newAuthError(http.StatusInternalServerError, "internal", "server error")
	}
	writeJSON(writer, failure.status, map[string]string{"error": failure.word, "message": failure.message})
}

// --- checks of the input ---

func normalEmail(text string) (string, error) {
	address, err := mail.ParseAddress(text)
	if err != nil || address.Address != text || !strings.Contains(text, "@") || len(text) > 254 {
		return "", newAuthError(http.StatusBadRequest, "bad_email", "not an e-mail address")
	}
	return strings.ToLower(text), nil
}

// checkNick: latin letters, digits, '-' and '_' (the font of the game has no others)
func checkNick(nick string) error {
	if len(nick) < nickMinimum || len(nick) > nickMaximum {
		return newAuthError(http.StatusBadRequest, "bad_nick", fmt.Sprintf("the nick: %d to %d characters", nickMinimum, nickMaximum))
	}
	for _, letter := range nick {
		if !(letter >= 'a' && letter <= 'z' || letter >= 'A' && letter <= 'Z' || letter >= '0' && letter <= '9' || letter == '-' || letter == '_') {
			return newAuthError(http.StatusBadRequest, "bad_nick", "the nick: latin letters, digits, '-' and '_'")
		}
	}
	return nil
}

func checkPassword(password string) error {
	if len(password) < passwordMinimum || len(password) > passwordMaximum {
		return newAuthError(http.StatusBadRequest, "weak_password", fmt.Sprintf("the password: %d to %d characters", passwordMinimum, passwordMaximum))
	}
	return nil
}

func randomCode() string {
	number, err := rand.Int(rand.Reader, big.NewInt(1000000))
	if err != nil {
		panic(err)
	}
	return fmt.Sprintf("%06d", number.Int64())
}

func randomToken() string {
	bytes := make([]byte, 32)
	if _, err := rand.Read(bytes); err != nil {
		panic(err)
	}
	return hex.EncodeToString(bytes)
}

func clientAddress(request *http.Request) string {
	host, _, err := net.SplitHostPort(request.RemoteAddr)
	if err != nil {
		return request.RemoteAddr
	}
	return host
}

// --- letters ---

func (service *authService) sendCode(account *Account, purpose string) error {
	now := service.now()
	if !service.limits.allow("letters:"+account.Email, lettersPerHour, time.Hour, now, true) {
		return newAuthError(http.StatusTooManyRequests, "too_many", "too many letters to this address, try in an hour")
	}
	code := randomCode()
	if err := service.store.SaveCode(account.ID, purpose, code, now, codeLifetime, codeAttempts); err != nil {
		return err
	}
	if service.logCodes {
		log.Printf("code %s for %s (%s) - mail_log_codes 1", code, account.Email, purpose)
	}
	subject, body := letterText(account.Nick, purpose, code)
	if err := service.mailer.Send(account.Email, subject, body); err != nil {
		log.Printf("letter to %s: %v", account.Email, err)
		return newAuthError(http.StatusBadGateway, "mail_failed", "the letter could not be sent, try again later")
	}
	log.Printf("letter to %s: %s code sent", account.Email, purpose)
	return nil
}

func letterText(nick, purpose, code string) (string, string) {
	if purpose == purposeReset {
		return "WALKER: код для смены пароля " + code,
			fmt.Sprintf("Пилот %s, код для смены пароля: %s\r\nКод действует 15 минут.\r\n"+
				"Если вы не просили сменить пароль, ничего не делайте: пароль останется прежним.\r\n\r\n"+
				"Pilot %s, the code to change the password: %s\r\nThe code is valid for 15 minutes.\r\n"+
				"If you did not ask for it, do nothing: the password stays the same.\r\n", nick, code, nick, code)
	}
	return "WALKER: код подтверждения " + code,
		fmt.Sprintf("Пилот %s, код подтверждения регистрации: %s\r\nВведите его в игре. Код действует 15 минут.\r\n"+
			"Если вы не регистрировались в WALKER, ничего не делайте: без кода аккаунт удалится через сутки.\r\n\r\n"+
			"Pilot %s, the registration code: %s\r\nEnter it in the game. The code is valid for 15 minutes.\r\n"+
			"If you did not register in WALKER, do nothing: without the code the account is removed in a day.\r\n", nick, code, nick, code)
}

// --- handlers ---

func (service *authService) handleRegister(request *http.Request, input *authRequest) (interface{}, error) {
	email, err := normalEmail(input.Email)
	if err != nil {
		return nil, err
	}
	if err := checkNick(input.Nick); err != nil {
		return nil, err
	}
	if err := checkPassword(input.Password); err != nil {
		return nil, err
	}
	existing, err := service.store.AccountByEmail(email)
	if err != nil && err != errNotFound {
		return nil, err
	}
	excludeID := int64(0)
	if existing != nil {
		if existing.Confirmed {
			return nil, newAuthError(http.StatusConflict, "email_taken", "this e-mail is already registered")
		}
		excludeID = existing.ID // registering again before confirming: the old one is replaced
	}
	taken, err := service.store.NickTaken(input.Nick, excludeID)
	if err != nil {
		return nil, err
	}
	if taken {
		return nil, newAuthError(http.StatusConflict, "nick_taken", "this nick is taken")
	}
	passwordHash, err := bcrypt.GenerateFromPassword([]byte(input.Password), bcrypt.DefaultCost)
	if err != nil {
		return nil, err
	}
	accountID, err := service.store.CreateAccount(email, input.Nick, string(passwordHash), service.now())
	if err != nil {
		return nil, err
	}
	account, err := service.store.AccountByID(accountID)
	if err != nil {
		return nil, err
	}
	log.Printf("registered %s (%s), waiting for the code", account.Email, account.Nick)
	if err := service.sendCode(account, purposeConfirm); err != nil {
		return nil, err
	}
	return map[string]interface{}{"status": "code_sent", "email": account.Email}, nil
}

func (service *authService) codeError(result codeCheck) error {
	switch result {
	case codeWrong:
		return newAuthError(http.StatusBadRequest, "bad_code", "wrong code")
	case codeExpired:
		return newAuthError(http.StatusBadRequest, "code_expired", "the code has expired, ask for a new one")
	case codeNoAttempts:
		return newAuthError(http.StatusTooManyRequests, "too_many", "too many wrong codes, ask for a new one")
	}
	return newAuthError(http.StatusBadRequest, "no_code", "no code was sent, ask for a new one")
}

func (service *authService) handleConfirm(request *http.Request, input *authRequest) (interface{}, error) {
	account, err := service.accountForCode(input.Email)
	if err != nil {
		return nil, err
	}
	if account.Confirmed {
		return nil, newAuthError(http.StatusConflict, "already_confirmed", "already confirmed, log in")
	}
	result, err := service.store.CheckCode(account.ID, purposeConfirm, input.Code, service.now())
	if err != nil {
		return nil, err
	}
	if result != codeOK {
		return nil, service.codeError(result)
	}
	if err := service.store.ConfirmAccount(account.ID, startCurrency); err != nil {
		return nil, err
	}
	log.Printf("confirmed %s (%s)", account.Email, account.Nick)
	return service.startSession(account.ID, request)
}

func (service *authService) handleResend(request *http.Request, input *authRequest) (interface{}, error) {
	account, err := service.accountForCode(input.Email)
	if err != nil {
		return nil, err
	}
	if account.Confirmed {
		return nil, newAuthError(http.StatusConflict, "already_confirmed", "already confirmed, log in")
	}
	if err := service.checkResendInterval(account, purposeConfirm); err != nil {
		return nil, err
	}
	if err := service.sendCode(account, purposeConfirm); err != nil {
		return nil, err
	}
	return map[string]interface{}{"status": "code_sent", "email": account.Email}, nil
}

func (service *authService) checkResendInterval(account *Account, purpose string) error {
	last, err := service.store.LastCodeTime(account.ID, purpose)
	if err != nil {
		return err
	}
	if wait := resendInterval - service.now().Sub(last); !last.IsZero() && wait > 0 {
		return newAuthError(http.StatusTooManyRequests, "too_soon", fmt.Sprintf("a new code in %d s", int(wait.Seconds())+1))
	}
	return nil
}

func (service *authService) accountForCode(text string) (*Account, error) {
	email, err := normalEmail(text)
	if err != nil {
		return nil, err
	}
	account, err := service.store.AccountByEmail(email)
	if err == errNotFound {
		return nil, newAuthError(http.StatusNotFound, "no_account", "no account with this e-mail")
	}
	return account, err
}

func (service *authService) handleLogin(request *http.Request, input *authRequest) (interface{}, error) {
	now := service.now()
	limitKey := "login:" + clientAddress(request)
	if !service.limits.allow(limitKey, loginFailures, loginWindow, now, false) {
		return nil, newAuthError(http.StatusTooManyRequests, "too_many", "too many failed logins, try in 15 minutes")
	}
	badLogin := newAuthError(http.StatusUnauthorized, "bad_login", "wrong e-mail or password")
	email, err := normalEmail(input.Email)
	if err != nil {
		service.limits.record(limitKey, now)
		return nil, badLogin
	}
	account, err := service.store.AccountByEmail(email)
	if err == errNotFound {
		service.limits.record(limitKey, now)
		return nil, badLogin
	}
	if err != nil {
		return nil, err
	}
	if bcrypt.CompareHashAndPassword([]byte(account.PasswordHash), []byte(input.Password)) != nil {
		service.limits.record(limitKey, now)
		return nil, badLogin
	}
	if !account.Confirmed {
		return nil, newAuthError(http.StatusForbidden, "not_confirmed", "the e-mail is not confirmed: enter the code from the letter")
	}
	if account.Banned {
		return nil, newAuthError(http.StatusForbidden, "banned", "the account is blocked")
	}
	return service.startSession(account.ID, request)
}

func (service *authService) startSession(accountID int64, request *http.Request) (interface{}, error) {
	now := service.now()
	token := randomToken()
	if err := service.store.CreateSession(accountID, token, clientAddress(request), now, sessionLifetime); err != nil {
		return nil, err
	}
	if err := service.store.TouchLogin(accountID, now); err != nil {
		return nil, err
	}
	account, err := service.store.AccountByID(accountID)
	if err != nil {
		return nil, err
	}
	return map[string]interface{}{"token": token, "account": account}, nil
}

func (service *authService) handleLogout(request *http.Request, input *authRequest) (interface{}, error) {
	token := bearerToken(request)
	if token == "" {
		return nil, newAuthError(http.StatusUnauthorized, "unauthorized", "no session")
	}
	if err := service.store.DeleteSession(token); err != nil {
		return nil, err
	}
	return map[string]string{"status": "logged_out"}, nil
}

// handleResetRequest: the same answer whether the address is registered or not
// (nobody learns from it whose e-mail plays)
func (service *authService) handleResetRequest(request *http.Request, input *authRequest) (interface{}, error) {
	email, err := normalEmail(input.Email)
	if err != nil {
		return nil, err
	}
	answer := map[string]interface{}{"status": "code_sent_if_registered", "email": email}
	account, err := service.store.AccountByEmail(email)
	if err == errNotFound || (err == nil && !account.Confirmed) {
		return answer, nil
	}
	if err != nil {
		return nil, err
	}
	if err := service.checkResendInterval(account, purposeReset); err != nil {
		return nil, err
	}
	if err := service.sendCode(account, purposeReset); err != nil {
		return nil, err
	}
	return answer, nil
}

func (service *authService) handleReset(request *http.Request, input *authRequest) (interface{}, error) {
	account, err := service.accountForCode(input.Email)
	if err != nil {
		return nil, err
	}
	if err := checkPassword(input.Password); err != nil {
		return nil, err
	}
	result, err := service.store.CheckCode(account.ID, purposeReset, input.Code, service.now())
	if err != nil {
		return nil, err
	}
	if result != codeOK {
		return nil, service.codeError(result)
	}
	passwordHash, err := bcrypt.GenerateFromPassword([]byte(input.Password), bcrypt.DefaultCost)
	if err != nil {
		return nil, err
	}
	if err := service.store.SetPassword(account.ID, string(passwordHash)); err != nil {
		return nil, err
	}
	if err := service.store.DeleteSessions(account.ID); err != nil {
		return nil, err
	}
	log.Printf("password changed for %s", account.Email)
	return service.startSession(account.ID, request)
}

func bearerToken(request *http.Request) string {
	header := request.Header.Get("Authorization")
	if !strings.HasPrefix(header, "Bearer ") {
		return ""
	}
	return strings.TrimSpace(strings.TrimPrefix(header, "Bearer "))
}

// sessionAccount: the account of the Bearer token, or an error for the answer
func (service *authService) sessionAccount(request *http.Request) (*Account, error) {
	token := bearerToken(request)
	if token == "" {
		return nil, newAuthError(http.StatusUnauthorized, "unauthorized", "no session")
	}
	accountID, err := service.store.SessionAccount(token, service.now())
	if err == errNotFound {
		return nil, newAuthError(http.StatusUnauthorized, "unauthorized", "the session has ended, log in again")
	}
	if err != nil {
		return nil, err
	}
	account, err := service.store.AccountByID(accountID)
	if err != nil {
		return nil, err
	}
	if account.Banned {
		return nil, newAuthError(http.StatusForbidden, "banned", "the account is blocked")
	}
	if service.activity != nil {
		service.activity(account.ID) // the control panel: pilots online and per period
	}
	return account, nil
}

func (service *authService) handleAccount(writer http.ResponseWriter, request *http.Request) {
	if request.Method != http.MethodGet {
		writeError(writer, newAuthError(http.StatusMethodNotAllowed, "method", "GET only"))
		return
	}
	account, err := service.sessionAccount(request)
	if err != nil {
		writeError(writer, err)
		return
	}
	writeJSON(writer, http.StatusOK, map[string]interface{}{"account": account})
}
