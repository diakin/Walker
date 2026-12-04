// Tests of the statistics and the page of the control panel (04.12.2026).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"image/png"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func TestParseStatus(test *testing.T) {
	text := "statusResponse\n\\sv_hostname\\^1Test\\mapname\\wk_site\\sv_maxclients\\8\\walker_uptime\\120\\walker_bytesIn\\1000\\walker_bytesOut\\5000\\walker_kinds\\hbh\n" +
		"3 50 \"^2Shell\"\n0 0 \"K7 Bot\"\n1 80 \"Rook\"\n"
	info, names := parseStatus(text)
	if info["mapname"] != "wk_site" || len(names) != 3 || names[0] != "^2Shell" || stripColors(names[0]) != "Shell" {
		test.Fatalf("%v %v", info, names)
	}
}

func TestStatsAndPanel(test *testing.T) {
	store, err := OpenStore(filepath.Join(test.TempDir(), "walker.db"))
	if err != nil {
		test.Fatal(err)
	}
	defer store.Close()
	clock := time.Date(2026, 12, 4, 12, 0, 5, 0, time.UTC)
	stats := newStatsCollector(store, func() time.Time { return clock })

	// a battle server: two people and a bot, then 10 s later the counters grew by 10 KB / 50 KB
	answer := func(bytesIn, bytesOut string, players string, kinds string) {
		stats.statusAnswer("127.0.0.1:27961", "statusResponse\n\\sv_hostname\\Test\\mapname\\wk_site\\sv_maxclients\\8\\walker_uptime\\60"+
			"\\walker_bytesIn\\"+bytesIn+"\\walker_bytesOut\\"+bytesOut+"\\walker_kinds\\"+kinds+"\n"+players)
	}
	answer("1000", "2000", "1 40 \"Shell\"\n0 0 \"Bot\"\n2 60 \"Rook\"\n", "hbh")
	clock = clock.Add(10 * time.Second)
	answer("11240", "53200", "1 40 \"Shell\"\n0 0 \"Bot\"\n2 60 \"Rook\"\n", "hbh")
	snapshot := stats.snapshot()
	if len(snapshot.Games) != 1 || len(snapshot.Games[0].Humans) != 2 || snapshot.Games[0].Bots != 1 || snapshot.Players != 2 {
		test.Fatalf("game: %+v", snapshot.Games)
	}
	if rate := snapshot.Games[0].RateIn; rate < 1023 || rate > 1025 {
		test.Fatalf("rate in %v", rate)
	}

	// pilots: two requests of one pilot in an hour - one line; another pilot
	stats.accountActive(7)
	stats.accountActive(7)
	stats.accountActive(9)
	stats.httpIn, stats.httpOut = 6000, 12000

	// samples over a minute boundary: the minute goes to the base
	for count := 0; count < 7; count++ {
		stats.sample()
		clock = clock.Add(10 * time.Second)
		answer("11240", "53200", "1 40 \"Shell\"\n", "h")
	}
	minutes, err := store.Minutes(0)
	if err != nil || len(minutes) != 1 || minutes[0].Accounts != 2 || minutes[0].Players < 1 || minutes[0].HTTPIn != 6000 {
		test.Fatalf("minutes: %+v %v", minutes, err)
	}
	period, err := store.PeriodStats(clock.Add(-time.Hour))
	if err != nil || period.Pilots != 2 || period.Players != 2 || period.PeakAccounts != 2 || period.HTTPBytes != 18000 {
		test.Fatalf("period: %+v %v", period, err)
	}

	// the page and a chart: this computer only
	panel := &panelService{stats: stats, store: store, listen: "127.0.0.1:8080", shutdown: func() {}}
	mux := http.NewServeMux()
	panel.register(mux)
	request := httptest.NewRequest("GET", "/panel?period=1h", nil)
	request.RemoteAddr = "127.0.0.1:50000"
	recorder := httptest.NewRecorder()
	mux.ServeHTTP(recorder, request)
	page := recorder.Body.String()
	for _, want := range []string{"СЕРВЕР АККАУНТОВ", "Пилотов онлайн</font></td><td><b>2</b>", "127.0.0.1:27961", "wk_site", "Shell", "/panel/chart.png?kind=traffic&period=1h"} {
		if !strings.Contains(page, want) {
			test.Fatalf("the page has no %q:\n%s", want, page)
		}
	}
	request = httptest.NewRequest("GET", "/panel/chart.png?kind=players&period=24h", nil)
	request.RemoteAddr = "127.0.0.1:50000"
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, request)
	if picture, err := png.Decode(recorder.Body); err != nil || picture.Bounds().Dx() != chartWidth {
		test.Fatalf("chart: %v", err)
	}
	request = httptest.NewRequest("GET", "/panel", nil)
	request.RemoteAddr = "192.168.1.5:50000"
	recorder = httptest.NewRecorder()
	mux.ServeHTTP(recorder, request)
	if recorder.Code != http.StatusForbidden {
		test.Fatalf("from another computer: %d", recorder.Code)
	}
}
