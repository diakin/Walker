// WALKER account server (the main server): accounts, registration with an e-mail
// code, the hangar on the server. Stage 1 (03.12.2026): settings, the SQLite base,
// GET /health and a test letter (-testmail); stage 2: registration, confirmation,
// login, password reset, GET /account (auth.go). Plan: walker/docs/account_server_plan.md.
//
// Built with Go 1.20 (the last Go whose programs run on Windows 7) for windows/amd64:
// one walker-server.exe for 64-bit Windows 7, 10 and 11 (DEVELOPMENT.md, section 18).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"flag"
	"fmt"
	"io"
	"log"
	"net"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// serverVersion is shown by /health and in the log
const serverVersion = "0.6.4 (panel)"

type serverState struct {
	settings *Settings
	store    *Store
	started  time.Time
}

func main() {
	settingsPath := flag.String("config", "", "settings file (default: walker-server.cfg next to the program)")
	testMail := flag.String("testmail", "", "send a test letter to this address and exit (\"ask\": ask for the address, wait for Enter - the shortcut of the installer)")
	testNet := flag.Bool("testnet", false, "check the connections to the mail services and exit")
	initConfig := flag.Bool("initconfig", false, "write walker-server.cfg from the defaults and WALKER_SMTP_* (the installer) and exit")
	stop := flag.Bool("stop", false, "stop the running server of these settings (POST /panel/shutdown) and exit: 0 - stopped or not running (the installer)")
	flag.Parse()

	baseDir := programDir()
	if *settingsPath == "" {
		*settingsPath = filepath.Join(baseDir, "walker-server.cfg")
	}
	if *initConfig {
		created, err := InitSettings(*settingsPath)
		if err != nil {
			fmt.Fprintf(os.Stderr, "settings %s: %v\n", *settingsPath, err)
			os.Exit(1)
		}
		if !created {
			fmt.Printf("settings %s: kept\n", *settingsPath)
		}
		return
	}
	if *stop {
		os.Exit(stopRunning(*settingsPath))
	}
	logFile := openLog(baseDir)
	if logFile != nil {
		defer logFile.Close()
	}
	log.Printf("WALKER account server %s", serverVersion)

	settings, created, err := LoadSettings(*settingsPath)
	if err != nil {
		log.Fatalf("settings %s: %v", *settingsPath, err)
	}
	if created {
		log.Printf("settings: %s created with defaults, fill in the mail settings", *settingsPath)
	}

	if *testNet {
		checkConnections(settings)
		return
	}
	if *testMail == "ask" {
		askTestMail(settings)
		return
	}
	if *testMail != "" {
		if err := sendTestMail(settings, *testMail); err != nil {
			os.Exit(1)
		}
		return
	}

	databasePath := settings.Path(baseDir, "database", "walker.db")
	store, err := OpenStore(databasePath)
	if err != nil {
		log.Fatalf("database %s: %v", databasePath, err)
	}
	defer store.Close()
	log.Printf("database: %s", databasePath)

	state := &serverState{settings: settings, store: store, started: time.Now()}
	mux := http.NewServeMux()
	mux.HandleFunc("/health", state.handleHealth)
	auth := &authService{store: store, mailer: NewMailer(settings), logCodes: settings.Number("mail_log_codes", 0) != 0,
		now: time.Now, limits: newRateLimits()}
	auth.register(mux)
	catalog, err := LoadCatalog()
	if err != nil {
		log.Fatalf("%v", err)
	}
	hangar := &hangarService{auth: auth, catalog: catalog, shopFree: settings.Number("shop_free", 1) != 0}
	hangar.register(mux)
	// the statistics of the control panel (04.12.2026, stats.go, panel.go)
	stats := newStatsCollector(store, time.Now)
	auth.activity = stats.accountActive
	for _, address := range strings.FieldsFunc(settings.Text("monitor_servers", ""), func(char rune) bool { return char == ',' || char == ' ' }) {
		stats.watch = append(stats.watch, address)
	}
	// the master of WALKER servers (04.12.2026, master.go)
	if listen := settings.Text("master_listen", "127.0.0.1:27950"); listen != "" && listen != "off" {
		master, err := startMaster(listen)
		if err != nil {
			log.Printf("master of WALKER servers on udp %s: %v - the list of servers does not work", listen, err)
		} else {
			mux.HandleFunc("/servers", master.handleServers)
			stats.masterIn, stats.masterOut = &master.bytesIn, &master.bytesOut
			stats.extra = func() []string {
				addresses := []string{}
				for _, server := range master.list() {
					addresses = append(addresses, server.Address)
				}
				return addresses
			}
		}
	}
	stats.start()
	log.Printf("catalog: %d robots, %d weapons; shop_free %v", len(catalog.Robots), len(catalog.Weapons), hangar.shopFree)
	if auth.logCodes {
		log.Printf("mail_log_codes 1: the codes of the letters also go to the log (testing only)")
	}
	if settings.Number("dev_page", 0) != 0 {
		mux.HandleFunc("/dev", handleDevPage)
		log.Printf("dev_page 1: the test page http://%s/dev", settings.Text("listen", "127.0.0.1:8080"))
	}
	go cleanupLoop(store)

	address := settings.Text("listen", "127.0.0.1:8080")
	server := &http.Server{Addr: address, Handler: stats.countTraffic(logRequests(mux)), ReadTimeout: 15 * time.Second, WriteTimeout: 15 * time.Second}
	panel := &panelService{stats: stats, store: store, listen: address, shutdown: func() {
		context, cancel := context.WithTimeout(context.Background(), 5*time.Second)
		defer cancel()
		server.Shutdown(context)
	}}
	panel.register(mux)
	log.Printf("listening on http://%s (the control panel: http://%s/panel)", address, address)
	if err := server.ListenAndServe(); err != nil && err != http.ErrServerClosed {
		log.Fatalf("listen %s: %v", address, err)
	}
	log.Printf("the server is stopped")
}

// cleanupLoop: expired sessions and codes, unconfirmed accounts older than a day - at the
// start and every hour
func cleanupLoop(store *Store) {
	for {
		if err := store.Cleanup(time.Now()); err != nil {
			log.Printf("cleanup: %v", err)
		}
		time.Sleep(time.Hour)
	}
}

// programDir: the folder of walker-server.exe (settings, base and logs live next to it)
func programDir() string {
	executable, err := os.Executable()
	if err != nil {
		return "."
	}
	return filepath.Dir(executable)
}

// openLog: the log goes to the console and to logs/walker-server.log
func openLog(baseDir string) *os.File {
	logDir := filepath.Join(baseDir, "logs")
	if err := os.MkdirAll(logDir, 0755); err != nil {
		return nil
	}
	file, err := os.OpenFile(filepath.Join(logDir, "walker-server.log"), os.O_CREATE|os.O_APPEND|os.O_WRONLY, 0644)
	if err != nil {
		return nil
	}
	log.SetOutput(io.MultiWriter(os.Stdout, file))
	return file
}

func logRequests(next http.Handler) http.Handler {
	return http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
		begin := time.Now()
		next.ServeHTTP(writer, request)
		if (strings.HasPrefix(request.URL.Path, "/panel") && request.URL.Path != "/panel/shutdown") || request.URL.Path == "/health" {
			return // the window of the panel asks every second or so
		}
		log.Printf("%s %s %s %v", request.RemoteAddr, request.Method, request.URL.Path, time.Since(begin).Round(time.Millisecond))
	})
}

func (state *serverState) handleHealth(writer http.ResponseWriter, request *http.Request) {
	accounts, err := state.store.CountAccounts()
	if err != nil {
		writeJSON(writer, http.StatusInternalServerError, map[string]string{"error": "database"})
		return
	}
	writeJSON(writer, http.StatusOK, map[string]interface{}{
		"status":   "ok",
		"version":  serverVersion,
		"accounts": accounts,
		"uptime":   int(time.Since(state.started).Seconds()),
	})
}

func writeJSON(writer http.ResponseWriter, status int, value interface{}) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	writer.WriteHeader(status)
	encoder := json.NewEncoder(writer)
	encoder.SetEscapeHTML(false)
	encoder.Encode(value)
}

// askTestMail (-testmail ask, 03.12.2026): the shortcut "check the mail" of the installer -
// the address is asked in the console window, the window waits for Enter
func askTestMail(settings *Settings) {
	reader := bufio.NewReader(os.Stdin)
	fmt.Print("\nАдрес для пробного письма (e-mail for the test letter): ")
	address, _ := reader.ReadString('\n')
	address = strings.TrimSpace(address)
	if address != "" {
		if sendTestMail(settings, address) == nil {
			fmt.Println("\nПисьмо отправлено. Проверьте почту, в том числе папку «Спам».")
		} else {
			fmt.Println("\nПисьмо не отправлено: причина в строке выше. Настройки почты - walker-server.cfg.")
		}
	}
	fmt.Print("\nНажмите Enter, чтобы закрыть окно. ")
	reader.ReadString('\n')
}

func sendTestMail(settings *Settings, address string) error {
	mailer := NewMailer(settings)
	subject := "WALKER: пробное письмо / test letter"
	body := fmt.Sprintf("Это пробное письмо сервера аккаунтов WALKER %s.\r\n"+
		"Если вы его получили, отправка писем настроена правильно.\r\n\r\n"+
		"This is a test letter of the WALKER account server.\r\n\r\n%s\r\n",
		serverVersion, time.Now().Format("02.01.2006 15:04:05"))
	if err := mailer.Send(address, subject, body); err != nil {
		log.Printf("test letter to %s: FAILED: %v", address, err)
		return err
	}
	log.Printf("test letter to %s: sent", address)
	return nil
}

// checkConnections (-testnet, 03.12.2026): TCP connections to the mail services on
// ports 465 and 587 and to two web sites on 443 - which of them this computer and
// its network let through. A refusal on every mail port while the sites open points
// at a block on this computer or network (antivirus, firewall, provider), not at the
// settings of the mailbox.
func checkConnections(settings *Settings) {
	targets := []string{
		"smtp.yandex.ru:465", "smtp.yandex.ru:587",
		"smtp.mail.ru:465", "smtp.mail.ru:587",
		"smtp.gmail.com:465", "smtp.gmail.com:587",
		"ya.ru:443", "github.com:443",
	}
	configured := net.JoinHostPort(settings.Text("smtp_host", ""), fmt.Sprint(settings.Number("smtp_port", 465)))
	if settings.Text("smtp_host", "") != "" {
		targets = append([]string{configured}, targets...)
	}
	log.Printf("connection check (smtp_host from walker-server.cfg first):")
	for _, target := range targets {
		begin := time.Now()
		connection, err := net.DialTimeout("tcp", target, 10*time.Second)
		if err != nil {
			log.Printf("  %-22s FAILED: %v", target, err)
			continue
		}
		greeting := ""
		if !strings.HasSuffix(target, ":443") && !strings.HasSuffix(target, ":465") {
			// 587: the server greets first ("220 ...")
			connection.SetReadDeadline(time.Now().Add(5 * time.Second))
			buffer := make([]byte, 128)
			if count, readErr := connection.Read(buffer); readErr == nil {
				greeting = " | " + strings.TrimSpace(string(buffer[:count]))
			}
		}
		connection.Close()
		log.Printf("  %-22s ok, %v%s", target, time.Since(begin).Round(time.Millisecond), greeting)
	}
}

// stopRunning: -stop - the server of the settings is asked to end (POST /panel/shutdown, from
// this computer) and awaited for 10 seconds. The exit code (the installer prints its own text
// by it: the console output of a program comes to the installer in another code page):
// 0 - stopped or not running; 1 - still answers; 2 - a server older than 0.6 (no
// /panel/shutdown), it is to be ended by the system
func stopRunning(settingsPath string) int {
	address := "127.0.0.1:8080"
	if _, err := os.Stat(settingsPath); err == nil {
		if settings, _, err := LoadSettings(settingsPath); err == nil {
			address = settings.Text("listen", address)
		}
	}
	host, port, err := net.SplitHostPort(address)
	if err != nil {
		host, port = "127.0.0.1", "8080"
	}
	if host == "" || host == "0.0.0.0" || host == "::" {
		host = "127.0.0.1"
	}
	base := "http://" + net.JoinHostPort(host, port)
	client := &http.Client{Timeout: 3 * time.Second}
	alive := func() (bool, string) {
		response, err := client.Get(base + "/health")
		if err != nil {
			return false, ""
		}
		defer response.Body.Close()
		var health struct {
			Version string `json:"version"`
		}
		json.NewDecoder(response.Body).Decode(&health)
		return true, health.Version
	}
	running, version := alive()
	if !running {
		fmt.Printf("no server at %s\n", base)
		return 0
	}
	fmt.Printf("server %s at %s\n", version, base)
	response, err := client.Post(base+"/panel/shutdown", "text/plain", nil)
	if err != nil {
		fmt.Printf("shutdown request: %v\n", err)
		return 1
	}
	response.Body.Close()
	if response.StatusCode != http.StatusOK {
		fmt.Printf("shutdown request: answer %d (a server without /panel/shutdown)\n", response.StatusCode)
		return 2
	}
	for wait := 0; wait < 20; wait++ {
		time.Sleep(500 * time.Millisecond)
		if running, _ = alive(); !running {
			fmt.Printf("the server at %s is stopped\n", base)
			return 0
		}
	}
	fmt.Printf("the server at %s still answers\n", base)
	return 1
}
