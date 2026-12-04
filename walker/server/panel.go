// The page of the control panel (04.12.2026): /panel - simple HTML for the browser component
// of the window walker-panel.exe (TIpHtmlPanel of Lazarus: no scripts, tables, pictures),
// /panel/chart.png - the charts, /panel/shutdown - the end of the server from the window.
// Answers to this computer only (127.0.0.1).
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"fmt"
	"html"
	"image"
	"image/color"
	"image/png"
	"log"
	"net"
	"net/http"
	"strconv"
	"strings"
	"time"
)

type panelService struct {
	stats    *statsCollector
	store    *Store
	listen   string
	shutdown func()
}

type panelPeriod struct {
	Key      string
	Title    string
	Duration time.Duration
}

var panelPeriods = []panelPeriod{
	{"1h", "час", time.Hour},
	{"24h", "сутки", 24 * time.Hour},
	{"7d", "7 дней", 7 * 24 * time.Hour},
	{"30d", "30 дней", 30 * 24 * time.Hour},
}

func findPeriod(key string) panelPeriod {
	for _, period := range panelPeriods {
		if period.Key == key {
			return period
		}
	}
	return panelPeriods[1]
}

// loopbackOnly: the panel and its commands - from this computer only
func loopbackOnly(next http.HandlerFunc) http.HandlerFunc {
	return func(writer http.ResponseWriter, request *http.Request) {
		host, _, err := net.SplitHostPort(request.RemoteAddr)
		if ip := net.ParseIP(host); err != nil || ip == nil || !ip.IsLoopback() {
			http.Error(writer, "the panel answers to this computer only", http.StatusForbidden)
			return
		}
		next(writer, request)
	}
}

func (panel *panelService) register(mux *http.ServeMux) {
	mux.HandleFunc("/panel", loopbackOnly(panel.handlePage))
	mux.HandleFunc("/panel/chart.png", loopbackOnly(panel.handleChart))
	mux.HandleFunc("/panel/shutdown", loopbackOnly(panel.handleShutdown))
}

// --- formats ---

func formatBytes(bytes float64) string {
	switch {
	case bytes >= 1<<30:
		return fmt.Sprintf("%.2f ГБ", bytes/(1<<30))
	case bytes >= 1<<20:
		return fmt.Sprintf("%.1f МБ", bytes/(1<<20))
	case bytes >= 1<<10:
		return fmt.Sprintf("%.1f КБ", bytes/(1<<10))
	}
	return fmt.Sprintf("%.0f Б", bytes)
}

func formatRate(bytesPerSecond float64) string {
	return formatBytes(bytesPerSecond) + "/с"
}

func formatDuration(seconds int64) string {
	if seconds < 0 {
		seconds = 0
	}
	days, hours, minutes := seconds/86400, seconds%86400/3600, seconds%3600/60
	switch {
	case days > 0:
		return fmt.Sprintf("%d дн %d ч %d мин", days, hours, minutes)
	case hours > 0:
		return fmt.Sprintf("%d ч %d мин", hours, minutes)
	}
	return fmt.Sprintf("%d мин %d с", minutes, seconds%60)
}

// --- the page ---

const (
	panelHead  = "#ffd8b0"
	panelTitle = "#c05000"
	colorOne   = "#2060c0" // pilots online; the account server
	colorTwo   = "#e07010" // players in battles; the battle servers
)

func (panel *panelService) handlePage(writer http.ResponseWriter, request *http.Request) {
	period := findPeriod(request.URL.Query().Get("period"))
	snapshot := panel.stats.snapshot()
	accounts, _ := panel.store.CountAccounts()
	var page strings.Builder
	write := func(format string, values ...interface{}) { fmt.Fprintf(&page, format, values...) }

	write(`<html><head><meta http-equiv="content-type" content="text/html; charset=utf-8"><title>WALKER</title></head>`)
	write(`<body bgcolor="#ffffff"><font face="Arial" size="2">`)

	// the account server
	write(`<font color="%s"><b>СЕРВЕР АККАУНТОВ</b></font> &nbsp; версия %s, адрес %s<br>`, panelTitle, html.EscapeString(serverVersion), html.EscapeString(panel.listen))
	write(`<table border="0" cellpadding="3" cellspacing="0">`)
	write(`<tr><td>Работает</td><td><b>%s</b> (с %s)</td></tr>`, formatDuration(int64(snapshot.Now.Sub(snapshot.Started).Seconds())), snapshot.Started.Format("02.01.2006 15:04"))
	write(`<tr><td>Пилотов в базе</td><td><b>%d</b></td></tr>`, accounts)
	write(`<tr><td><font color="%s">Пилотов онлайн</font></td><td><b>%d</b> (обращались за последние 5 минут)</td></tr>`, colorOne, snapshot.Accounts)
	write(`<tr><td><font color="%s">Игроков в боях</font></td><td><b>%d</b></td></tr>`, colorTwo, snapshot.Players)
	write(`<tr><td>Трафик сервера аккаунтов</td><td>сейчас: приём <b>%s</b>, отдача <b>%s</b>; с запуска: %s / %s</td></tr>`,
		formatRate(snapshot.Current.HTTPIn), formatRate(snapshot.Current.HTTPOut), formatBytes(float64(snapshot.HTTPIn)), formatBytes(float64(snapshot.HTTPOut)))
	write(`<tr><td>Трафик серверов боя</td><td>сейчас: приём <b>%s</b>, отдача <b>%s</b></td></tr>`,
		formatRate(snapshot.Current.GameIn), formatRate(snapshot.Current.GameOut))
	write(`</table><br>`)

	// the battle servers
	write(`<font color="%s"><b>СЕРВЕРЫ БОЯ</b></font><br>`, panelTitle)
	if len(snapshot.Games) == 0 {
		write(`Нет серверов боя: запущенный выделенный сервер (dedicated 2) появится здесь после регистрации у мастера.<br><br>`)
	} else {
		write(`<table border="1" cellpadding="3" cellspacing="0">`)
		write(`<tr bgcolor="%s"><td>Сервер</td><td>Адрес</td><td>Карта</td><td>Игроки</td><td>Боты</td><td>Работает</td><td>Трафик сейчас</td><td>Трафик с запуска</td><td>Состояние</td></tr>`, panelHead)
		for _, game := range snapshot.Games {
			state := `<font color="#208020">отвечает</font>`
			if snapshot.Now.Sub(game.LastAnswer) > gameSilentAfter {
				state = fmt.Sprintf(`<font color="#c00000">не отвечает %s</font>`, formatDuration(int64(snapshot.Now.Sub(game.LastAnswer).Seconds())))
			}
			names := ""
			if len(game.Humans) > 0 {
				names = "<br><font size=\"1\">" + html.EscapeString(strings.Join(game.Humans, ", ")) + "</font>"
			}
			write(`<tr><td>%s</td><td>%s</td><td>%s</td><td><b>%d</b> из %d%s</td><td>%d</td><td>%s</td><td>%s / %s</td><td>%s / %s</td><td>%s</td></tr>`,
				html.EscapeString(game.Hostname), game.Address, html.EscapeString(game.Map), len(game.Humans), game.MaxClients, names, game.Bots,
				formatDuration(int64(game.Uptime)), formatRate(game.RateIn), formatRate(game.RateOut),
				formatBytes(game.BytesIn), formatBytes(game.BytesOut), state)
		}
		write(`</table><br>`)
	}

	// the periods
	write(`<font color="%s"><b>ЗА ПЕРИОДЫ</b></font><br>`, panelTitle)
	write(`<table border="1" cellpadding="3" cellspacing="0"><tr bgcolor="%s"><td></td>`, panelHead)
	rows := [7][]string{}
	for _, item := range panelPeriods {
		write(`<td align="center">за %s</td>`, item.Title)
		stats, err := panel.store.PeriodStats(snapshot.Now.Add(-item.Duration))
		if err != nil {
			log.Printf("panel: %v", err)
		}
		values := []string{strconv.Itoa(stats.Pilots), strconv.Itoa(stats.Players), strconv.Itoa(stats.Registrations),
			strconv.Itoa(stats.PeakAccounts), strconv.Itoa(stats.PeakPlayers), formatBytes(float64(stats.HTTPBytes)), formatBytes(float64(stats.GameBytes))}
		for index, value := range values {
			rows[index] = append(rows[index], value)
		}
	}
	write(`</tr>`)
	titles := []string{"Побывало пилотов (сервер аккаунтов)", "Побывало игроков в боях", "Новых регистраций", "Больше всего пилотов онлайн",
		"Больше всего игроков в боях", "Трафик сервера аккаунтов", "Трафик серверов боя"}
	for index, title := range titles {
		write(`<tr><td>%s</td>`, title)
		for _, value := range rows[index] {
			write(`<td align="right">%s</td>`, value)
		}
		write(`</tr>`)
	}
	write(`</table><font size="1">Трафик и пики считаются с минутных записей: время, когда сервер аккаунтов был выключен, не входит.</font><br><br>`)

	// the charts
	write(`<font color="%s"><b>ГРАФИКИ</b></font> &nbsp; `, panelTitle)
	for _, item := range panelPeriods {
		if item.Key == period.Key {
			write(`<b>[%s]</b> &nbsp; `, item.Title)
		} else {
			write(`<a href="/panel?period=%s">%s</a> &nbsp; `, item.Key, item.Title)
		}
	}
	from := snapshot.Now.Add(-period.Duration)
	for _, kind := range []string{"players", "traffic"} {
		_, peakOne, peakTwo := panel.series(kind, period, snapshot.Now)
		write(`<br><br>`)
		if kind == "players" {
			write(`<font color="%s">■ пилоты онлайн (макс. %.0f)</font> &nbsp; <font color="%s">■ игроки в боях (макс. %.0f)</font><br>`, colorOne, peakOne, colorTwo, peakTwo)
		} else {
			write(`<font color="%s">■ сервер аккаунтов (макс. %s)</font> &nbsp; <font color="%s">■ серверы боя (макс. %s)</font> &nbsp; приём + отдача<br>`,
				colorOne, formatRate(peakOne), colorTwo, formatRate(peakTwo))
		}
		write(`<img src="/panel/chart.png?kind=%s&period=%s&t=%d" width="%d" height="%d" border="1"><br>`, kind, period.Key, snapshot.Now.Unix(), chartWidth, chartHeight)
		write(`<table width="%d" border="0" cellpadding="0" cellspacing="0"><tr><td><font size="1">%s</font></td><td align="right"><font size="1">%s</font></td></tr></table>`,
			chartWidth, from.Format("02.01 15:04"), snapshot.Now.Format("02.01 15:04"))
	}
	write(`<br><font size="1">Обновлено %s</font></font></body></html>`, snapshot.Now.Format("15:04:05"))

	writer.Header().Set("Content-Type", "text/html; charset=utf-8")
	writer.Header().Set("Cache-Control", "no-store")
	writer.Write([]byte(page.String()))
}

// --- the charts ---

const (
	chartWidth  = 640
	chartHeight = 140
)

type chartPoint struct {
	Time     int64
	One, Two float64
}

// series: the points of a chart and the highest values; players: pilots online and players
// in battles; traffic: bytes per second of the account server and of the battle servers
func (panel *panelService) series(kind string, period panelPeriod, now time.Time) ([]chartPoint, float64, float64) {
	from := now.Add(-period.Duration).Unix()
	points := []chartPoint{}
	if period.Duration <= time.Hour {
		for _, sample := range panel.stats.recentSamples(from) {
			point := chartPoint{Time: sample.Time}
			if kind == "players" {
				point.One, point.Two = float64(sample.Accounts), float64(sample.Players)
			} else {
				point.One, point.Two = sample.HTTPIn+sample.HTTPOut, sample.GameIn+sample.GameOut
			}
			points = append(points, point)
		}
	} else {
		minutes, err := panel.store.Minutes(from)
		if err != nil {
			log.Printf("panel: %v", err)
		}
		// buckets: one per two pixels; counts - the highest, traffic - the average
		bucket := int64(period.Duration.Seconds()) / (chartWidth / 2)
		if bucket < 60 {
			bucket = 60
		}
		var current *chartPoint
		count := 0
		for _, minute := range minutes {
			start := minute.Time / bucket * bucket
			if current == nil || current.Time != start {
				if current != nil && kind == "traffic" && count > 0 {
					current.One, current.Two = current.One/float64(count), current.Two/float64(count)
				}
				points = append(points, chartPoint{Time: start})
				current, count = &points[len(points)-1], 0
			}
			count++
			if kind == "players" {
				current.One = maxFloat(current.One, float64(minute.Accounts))
				current.Two = maxFloat(current.Two, float64(minute.Players))
			} else {
				current.One += float64(minute.HTTPIn+minute.HTTPOut) / 60
				current.Two += float64(minute.GameIn+minute.GameOut) / 60
			}
		}
		if current != nil && kind == "traffic" && count > 0 {
			current.One, current.Two = current.One/float64(count), current.Two/float64(count)
		}
	}
	peakOne, peakTwo := 0.0, 0.0
	for _, point := range points {
		peakOne, peakTwo = maxFloat(peakOne, point.One), maxFloat(peakTwo, point.Two)
	}
	return points, peakOne, peakTwo
}

func maxFloat(left, right float64) float64 {
	if left > right {
		return left
	}
	return right
}

func parseHexColor(text string) color.RGBA {
	value, _ := strconv.ParseUint(strings.TrimPrefix(text, "#"), 16, 32)
	return color.RGBA{uint8(value >> 16), uint8(value >> 8), uint8(value), 255}
}

func (panel *panelService) handleChart(writer http.ResponseWriter, request *http.Request) {
	kind := request.URL.Query().Get("kind")
	period := findPeriod(request.URL.Query().Get("period"))
	now := panel.stats.now()
	points, peakOne, peakTwo := panel.series(kind, period, now)
	writer.Header().Set("Content-Type", "image/png")
	writer.Header().Set("Cache-Control", "no-store")
	png.Encode(writer, drawChart(points, now.Add(-period.Duration).Unix(), now.Unix(), maxFloat(peakOne, peakTwo), period))
}

// drawChart: two lines over a grid; the scale is the higher of the two maxima (the same for
// both lines); a gap longer than three steps is not joined (the server was off)
func drawChart(points []chartPoint, from, to int64, peak float64, period panelPeriod) *image.RGBA {
	picture := image.NewRGBA(image.Rect(0, 0, chartWidth, chartHeight))
	grid := color.RGBA{225, 225, 225, 255}
	for index := range picture.Pix {
		picture.Pix[index] = 255 // white
	}
	for line := 1; line < 4; line++ {
		y := chartHeight * line / 4
		for x := 0; x < chartWidth; x++ {
			picture.Set(x, y, grid)
		}
	}
	divisions := map[string]int{"1h": 6, "24h": 24, "7d": 7, "30d": 30}[period.Key]
	for line := 1; line < divisions; line++ {
		x := chartWidth * line / divisions
		for y := 0; y < chartHeight; y++ {
			picture.Set(x, y, grid)
		}
	}
	if peak <= 0 {
		peak = 1
	}
	peak *= 1.1
	position := func(point chartPoint, value float64) (int, int) {
		x := int(float64(point.Time-from) / float64(to-from) * float64(chartWidth-1))
		y := chartHeight - 2 - int(value/peak*float64(chartHeight-4))
		return x, y
	}
	gapLimit := int64(3 * 60)
	if period.Duration <= time.Hour {
		gapLimit = int64(3 * statsSampleEvery.Seconds())
	} else if len(points) > 1 {
		gapLimit = 3 * (points[1].Time - points[0].Time)
		if gapLimit < 180 {
			gapLimit = 180
		}
	}
	for serie, lineColor := range []color.RGBA{parseHexColor(colorOne), parseHexColor(colorTwo)} {
		for index := 1; index < len(points); index++ {
			if points[index].Time-points[index-1].Time > gapLimit {
				continue
			}
			valueOf := func(point chartPoint) float64 {
				if serie == 0 {
					return point.One
				}
				return point.Two
			}
			x1, y1 := position(points[index-1], valueOf(points[index-1]))
			x2, y2 := position(points[index], valueOf(points[index]))
			drawLine(picture, x1, y1, x2, y2, lineColor)
			drawLine(picture, x1, y1-1, x2, y2-1, lineColor)
		}
	}
	return picture
}

func drawLine(picture *image.RGBA, x1, y1, x2, y2 int, lineColor color.RGBA) {
	deltaX, deltaY := absInt(x2-x1), -absInt(y2-y1)
	stepX, stepY := 1, 1
	if x1 > x2 {
		stepX = -1
	}
	if y1 > y2 {
		stepY = -1
	}
	errorTerm := deltaX + deltaY
	for {
		picture.Set(x1, y1, lineColor)
		if x1 == x2 && y1 == y2 {
			return
		}
		doubled := 2 * errorTerm
		if doubled >= deltaY {
			errorTerm += deltaY
			x1 += stepX
		}
		if doubled <= deltaX {
			errorTerm += deltaX
			y1 += stepY
		}
	}
}

func absInt(value int) int {
	if value < 0 {
		return -value
	}
	return value
}

// handleShutdown: POST from the window - the server ends after the answer
func (panel *panelService) handleShutdown(writer http.ResponseWriter, request *http.Request) {
	if request.Method != http.MethodPost {
		http.Error(writer, "POST only", http.StatusMethodNotAllowed)
		return
	}
	writeJSON(writer, http.StatusOK, map[string]string{"status": "stopping"})
	log.Printf("panel: stop requested from the control panel")
	go func() {
		time.Sleep(200 * time.Millisecond)
		panel.shutdown()
	}()
}
