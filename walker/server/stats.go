// The statistics of the control panel (04.12.2026): the traffic of the account server, the
// pilots online, the battle servers (getstatus every 5 seconds: players, bots, traffic of the
// process), a sample every 10 seconds (the last 24 hours in memory) and a minute in the base
// (30 days). The panel page: panel.go; the window: walker/panel (Lazarus).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"bytes"
	"log"
	"net"
	"net/http"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"
)

const (
	statsSampleEvery = 10 * time.Second
	statsPollEvery   = 20 * time.Second
	statsKeepSamples = 24 * 60 * 6 // 24 hours of samples
	onlineWindow     = 5 * time.Minute
	visitGap         = 60 * time.Second // a player away longer: the next time is a new visit
	gameSilentAfter  = 50 * time.Second // a battle server without an answer (2 polls missed): offline
)

// statsSample: one sample; the rates are bytes per second
type statsSample struct {
	Time     int64
	Accounts int
	Players  int
	HTTPIn   float64
	HTTPOut  float64
	GameIn   float64
	GameOut  float64
}

// gameStatus: a battle server as the last getstatus told
type gameStatus struct {
	Address    string
	Hostname   string
	Map        string
	Humans     []string
	Bots       int
	MaxClients int
	Uptime     int
	BytesIn    float64
	BytesOut   float64
	RateIn     float64
	RateOut    float64
	LastAnswer time.Time
	answerAt   time.Time // of the counters of the previous answer
}

type statsCollector struct {
	store   *Store
	now     func() time.Time
	started time.Time
	extra   func() []string // addresses of battle servers to watch (the master list)

	httpIn, httpOut     int64 // atomic: bytes of HTTP since the start
	masterIn, masterOut *int64

	mutex        sync.Mutex
	accountsSeen map[int64]time.Time // the last request of a pilot
	hourMarked   map[int64]int64     // the hour already written for a pilot
	games        map[string]*gameStatus
	visits       map[string]int64     // "server|name" -> the open visit
	visitSeen    map[string]time.Time // "server|name" -> last seen
	samples      []statsSample
	minute       statsMinute
	lastHTTPIn   int64
	lastHTTPOut  int64
	watch        []string // addresses from the setting monitor_servers
}

func newStatsCollector(store *Store, now func() time.Time) *statsCollector {
	return &statsCollector{store: store, now: now, started: now(), accountsSeen: map[int64]time.Time{},
		hourMarked: map[int64]int64{}, games: map[string]*gameStatus{}, visits: map[string]int64{},
		visitSeen: map[string]time.Time{}}
}

// countTraffic: the HTTP bytes of every request (the headers roughly: the request line,
// the status line and the content type)
func (stats *statsCollector) countTraffic(next http.Handler) http.Handler {
	return http.HandlerFunc(func(writer http.ResponseWriter, request *http.Request) {
		if strings.HasPrefix(request.URL.Path, "/panel") || request.URL.Path == "/health" {
			next.ServeHTTP(writer, request) // the window of the panel itself: not the traffic of the players
			return
		}
		counter := &countingWriter{ResponseWriter: writer}
		next.ServeHTTP(counter, request)
		headerSize := int64(len(request.Method) + len(request.URL.String()) + 200)
		for key, values := range request.Header {
			for _, value := range values {
				headerSize += int64(len(key) + len(value) + 4)
			}
		}
		if request.ContentLength > 0 {
			headerSize += request.ContentLength
		}
		atomic.AddInt64(&stats.httpIn, headerSize)
		atomic.AddInt64(&stats.httpOut, counter.written+150)
	})
}

type countingWriter struct {
	http.ResponseWriter
	written int64
}

func (writer *countingWriter) Write(data []byte) (int, error) {
	count, err := writer.ResponseWriter.Write(data)
	writer.written += int64(count)
	return count, err
}

// accountActive: a request of a pilot with a session
func (stats *statsCollector) accountActive(accountID int64) {
	now := stats.now()
	hour := now.Unix() / 3600
	stats.mutex.Lock()
	stats.accountsSeen[accountID] = now
	write := stats.hourMarked[accountID] != hour
	stats.hourMarked[accountID] = hour
	stats.mutex.Unlock()
	if write {
		if err := stats.store.MarkActivity(accountID, hour); err != nil {
			log.Printf("stats: %v", err)
		}
	}
}

func (stats *statsCollector) accountsOnline(now time.Time) int {
	count := 0
	for accountID, seen := range stats.accountsSeen {
		if now.Sub(seen) <= onlineWindow {
			count++
		} else if now.Sub(seen) > time.Hour {
			delete(stats.accountsSeen, accountID)
			delete(stats.hourMarked, accountID)
		}
	}
	return count
}

// start: the poll of the battle servers and the samples
func (stats *statsCollector) start() {
	go func() {
		for range time.Tick(statsPollEvery) {
			stats.pollGames()
		}
	}()
	go func() {
		for range time.Tick(statsSampleEvery) {
			stats.sample()
		}
	}()
	go func() {
		for {
			if err := stats.store.CleanupStats(stats.now()); err != nil {
				log.Printf("stats cleanup: %v", err)
			}
			time.Sleep(6 * time.Hour)
		}
	}()
}

// pollGames: getstatus to every battle server, the answers for a second
func (stats *statsCollector) pollGames() {
	addresses := map[string]bool{}
	for _, address := range stats.watch {
		addresses[address] = true
	}
	if stats.extra != nil {
		for _, address := range stats.extra() {
			addresses[address] = true
		}
	}
	stats.mutex.Lock()
	for address := range stats.games {
		addresses[address] = true // known ones are asked until they leave the list
	}
	stats.mutex.Unlock()
	if len(addresses) == 0 {
		stats.closeVisits()
		return
	}
	connection, err := net.ListenUDP("udp4", nil)
	if err != nil {
		return
	}
	defer connection.Close()
	for address := range addresses {
		if target, err := net.ResolveUDPAddr("udp4", address); err == nil {
			connection.WriteToUDP(append(append([]byte{}, outOfBand...), "getstatus panel"...), target)
		}
	}
	buffer := make([]byte, 16384)
	deadline := time.Now().Add(time.Second)
	for {
		connection.SetReadDeadline(deadline)
		count, from, err := connection.ReadFromUDP(buffer)
		if err != nil {
			break
		}
		if count > 4 && bytes.Equal(buffer[:4], outOfBand) {
			stats.statusAnswer(from.String(), string(buffer[4:count]))
		}
	}
	stats.closeVisits()
}

// parseStatus: "statusResponse\n\key\value...\n<score> <ping> "<name>"\n..."
func parseStatus(text string) (map[string]string, []string) {
	lines := strings.Split(strings.TrimRight(text, "\n\x00"), "\n")
	if len(lines) < 2 || !strings.HasPrefix(lines[0], "statusResponse") {
		return nil, nil
	}
	info := parseInfo(lines[1])
	names := []string{}
	for _, line := range lines[2:] {
		if start := strings.Index(line, "\""); start >= 0 && strings.HasSuffix(line, "\"") && len(line) > start+1 {
			names = append(names, line[start+1:len(line)-1])
		}
	}
	return info, names
}

// stripColors: the ^1 color codes of Quake III names
func stripColors(name string) string {
	var clean strings.Builder
	for index := 0; index < len(name); index++ {
		if name[index] == '^' && index+1 < len(name) && name[index+1] != '^' {
			index++
			continue
		}
		clean.WriteByte(name[index])
	}
	return clean.String()
}

func (stats *statsCollector) statusAnswer(address, text string) {
	info, names := parseStatus(text)
	if info == nil {
		return
	}
	now := stats.now()
	kinds := info["walker_kinds"]
	humans, bots := []string{}, 0
	for index, name := range names {
		if index < len(kinds) && kinds[index] == 'b' {
			bots++
		} else {
			humans = append(humans, stripColors(name))
		}
	}
	bytesIn, _ := strconv.ParseFloat(info["walker_bytesIn"], 64)
	bytesOut, _ := strconv.ParseFloat(info["walker_bytesOut"], 64)
	stats.mutex.Lock()
	game := stats.games[address]
	if game == nil {
		game = &gameStatus{Address: address}
		stats.games[address] = game
	}
	if !game.answerAt.IsZero() && bytesIn >= game.BytesIn && bytesOut >= game.BytesOut {
		seconds := now.Sub(game.answerAt).Seconds()
		if seconds > 0.5 {
			game.RateIn, game.RateOut = (bytesIn-game.BytesIn)/seconds, (bytesOut-game.BytesOut)/seconds
		}
	} else {
		game.RateIn, game.RateOut = 0, 0 // the first answer, or the server was restarted
	}
	game.Hostname, game.Map = stripColors(info["sv_hostname"]), info["mapname"]
	game.MaxClients, _ = strconv.Atoi(info["sv_maxclients"])
	game.Uptime, _ = strconv.Atoi(info["walker_uptime"])
	game.Humans, game.Bots = humans, bots
	game.BytesIn, game.BytesOut, game.answerAt, game.LastAnswer = bytesIn, bytesOut, now, now
	present := []string{}
	for _, name := range humans {
		present = append(present, address+"|"+name)
	}
	stats.mutex.Unlock()
	for _, key := range present {
		stats.seeVisit(key, now)
	}
}

// seeVisit: a player is on a server now
func (stats *statsCollector) seeVisit(key string, now time.Time) {
	stats.mutex.Lock()
	visitID, open := stats.visits[key]
	stats.visitSeen[key] = now
	stats.mutex.Unlock()
	if open {
		stats.store.ContinueVisit(visitID, now.Unix())
		return
	}
	parts := strings.SplitN(key, "|", 2)
	visitID, err := stats.store.StartVisit(parts[0], parts[1], now.Unix())
	if err != nil {
		log.Printf("stats: %v", err)
		return
	}
	stats.mutex.Lock()
	stats.visits[key] = visitID
	stats.mutex.Unlock()
}

// closeVisits: players away longer than visitGap; servers silent for an hour leave the list
func (stats *statsCollector) closeVisits() {
	now := stats.now()
	stats.mutex.Lock()
	defer stats.mutex.Unlock()
	for key, seen := range stats.visitSeen {
		if now.Sub(seen) > visitGap {
			delete(stats.visitSeen, key)
			delete(stats.visits, key)
		}
	}
	for address, game := range stats.games {
		if now.Sub(game.LastAnswer) > time.Hour {
			delete(stats.games, address)
		}
	}
}

// sample: every 10 seconds; every minute a line in the base
func (stats *statsCollector) sample() {
	now := stats.now()
	httpIn, httpOut := atomic.LoadInt64(&stats.httpIn), atomic.LoadInt64(&stats.httpOut)
	if stats.masterIn != nil {
		httpIn += atomic.LoadInt64(stats.masterIn)
		httpOut += atomic.LoadInt64(stats.masterOut)
	}
	stats.mutex.Lock()
	sample := statsSample{Time: now.Unix(), Accounts: stats.accountsOnline(now)}
	seconds := statsSampleEvery.Seconds()
	sample.HTTPIn = float64(httpIn-stats.lastHTTPIn) / seconds
	sample.HTTPOut = float64(httpOut-stats.lastHTTPOut) / seconds
	stats.lastHTTPIn, stats.lastHTTPOut = httpIn, httpOut
	for _, game := range stats.games {
		if now.Sub(game.LastAnswer) <= gameSilentAfter {
			sample.Players += len(game.Humans)
			sample.GameIn += game.RateIn
			sample.GameOut += game.RateOut
		}
	}
	stats.samples = append(stats.samples, sample)
	if len(stats.samples) > statsKeepSamples {
		stats.samples = stats.samples[len(stats.samples)-statsKeepSamples:]
	}
	// the minute
	minuteTime := now.Unix() / 60 * 60
	var finished *statsMinute
	if stats.minute.Time != 0 && stats.minute.Time != minuteTime {
		done := stats.minute
		finished = &done
		stats.minute = statsMinute{}
	}
	if stats.minute.Time == 0 {
		stats.minute.Time = minuteTime
	}
	if sample.Accounts > stats.minute.Accounts {
		stats.minute.Accounts = sample.Accounts
	}
	if sample.Players > stats.minute.Players {
		stats.minute.Players = sample.Players
	}
	stats.minute.HTTPIn += int64(sample.HTTPIn * seconds)
	stats.minute.HTTPOut += int64(sample.HTTPOut * seconds)
	stats.minute.GameIn += int64(sample.GameIn * seconds)
	stats.minute.GameOut += int64(sample.GameOut * seconds)
	stats.mutex.Unlock()
	if finished != nil {
		if err := stats.store.SaveMinute(*finished); err != nil {
			log.Printf("stats: %v", err)
		}
	}
}

// snapshot: what the panel shows now
type statsSnapshot struct {
	Now      time.Time
	Started  time.Time
	Accounts int
	Players  int
	Current  statsSample
	HTTPIn   int64
	HTTPOut  int64
	Games    []gameStatus
}

func (stats *statsCollector) snapshot() statsSnapshot {
	now := stats.now()
	stats.mutex.Lock()
	defer stats.mutex.Unlock()
	snapshot := statsSnapshot{Now: now, Started: stats.started, Accounts: stats.accountsOnline(now),
		HTTPIn: atomic.LoadInt64(&stats.httpIn), HTTPOut: atomic.LoadInt64(&stats.httpOut)}
	if stats.masterIn != nil {
		snapshot.HTTPIn += atomic.LoadInt64(stats.masterIn)
		snapshot.HTTPOut += atomic.LoadInt64(stats.masterOut)
	}
	if len(stats.samples) > 0 {
		snapshot.Current = stats.samples[len(stats.samples)-1]
	}
	for _, game := range stats.games {
		copied := *game
		copied.Humans = append([]string{}, game.Humans...)
		snapshot.Games = append(snapshot.Games, copied)
		if now.Sub(game.LastAnswer) <= gameSilentAfter {
			snapshot.Players += len(game.Humans)
		}
	}
	sort.Slice(snapshot.Games, func(left, right int) bool { return snapshot.Games[left].Address < snapshot.Games[right].Address })
	return snapshot
}

// recentSamples: the samples of the memory from the time on
func (stats *statsCollector) recentSamples(from int64) []statsSample {
	stats.mutex.Lock()
	defer stats.mutex.Unlock()
	index := sort.Search(len(stats.samples), func(index int) bool { return stats.samples[index].Time >= from })
	return append([]statsSample{}, stats.samples[index:]...)
}
