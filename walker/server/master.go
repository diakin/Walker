// The master of WALKER servers (04.12.2026): the list of servers for the browser of the
// game ("Servers: Internet"), in place of master.quake3arena.com of id Software.
//
// The protocol of the Quake III masters over UDP, every packet begins with 0xFFFFFFFF:
//
//	game server -> master:  heartbeat WALKER                (every 5 minutes, at the start and
//	                                                         the end, sv_master1)
//	master -> game server:  getinfo <challenge>
//	game server -> master:  infoResponse\n\challenge\...\protocol\87\gamename\WALKER\...
//	game client -> master:  getservers 87 [empty] [full]    (cl_master)
//	master -> game client:  getserversResponse\<ip:4><port:2>\...\EOT\0\0\0
//
// A server gets into the list only with the challenge of the master, the protocol of
// WALKER (PROTOCOL_VERSION in code/qcommon/qcommon.h) and gamename WALKER
// (GAMENAME_FOR_MASTER), so the servers of Quake III and of other games stay out. A
// server that does not answer the getinfo after its heartbeat (it is going down) leaves
// the list at once, a silent one - 15 minutes after its last answer.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"bytes"
	"crypto/rand"
	"encoding/binary"
	"encoding/hex"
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
	gameProtocol     = 87       // PROTOCOL_VERSION, code/qcommon/qcommon.h
	gameNameMaster   = "WALKER" // GAMENAME_FOR_MASTER
	masterServerLife = 15 * time.Minute
	masterAnswerWait = 5 * time.Second // for the infoResponse after a heartbeat
	masterPerPacket  = 180             // servers in one getserversResponse (7 bytes each)
	masterMaxServers = 4096
	masterQueryLimit = 10 // getservers from one address in 10 seconds
)

var outOfBand = []byte{0xff, 0xff, 0xff, 0xff}

type gameServer struct {
	Address   string    `json:"address"`
	Hostname  string    `json:"hostname"`
	Map       string    `json:"map"`
	Clients   int       `json:"clients"`
	MaxClient int       `json:"max_clients"`
	GameType  int       `json:"gametype"`
	Seen      time.Time `json:"seen"`
	address   *net.UDPAddr
}

type masterQuery struct {
	challenge string
	sent      time.Time
}

type masterServer struct {
	connection *net.UDPConn
	now        func() time.Time

	bytesIn, bytesOut int64 // atomic: the traffic of the master (the control panel, stats.go)

	mutex   sync.Mutex
	servers map[string]*gameServer  // by "ip:port"
	pending map[string]*masterQuery // getinfo sent, the answer awaited
	queries map[string][]time.Time  // getservers of an address (a limit against floods)
}

func startMaster(listen string) (*masterServer, error) {
	address, err := net.ResolveUDPAddr("udp4", listen)
	if err != nil {
		return nil, err
	}
	connection, err := net.ListenUDP("udp4", address)
	if err != nil {
		return nil, err
	}
	master := newMaster(connection, time.Now)
	go master.readLoop()
	go master.cleanupLoop()
	log.Printf("master of WALKER servers on udp %s (protocol %d, gamename %s)", connection.LocalAddr(), gameProtocol, gameNameMaster)
	return master, nil
}

func newMaster(connection *net.UDPConn, now func() time.Time) *masterServer {
	return &masterServer{connection: connection, now: now, servers: map[string]*gameServer{},
		pending: map[string]*masterQuery{}, queries: map[string][]time.Time{}}
}

func (master *masterServer) readLoop() {
	buffer := make([]byte, 2048)
	for {
		count, from, err := master.connection.ReadFromUDP(buffer)
		if err != nil {
			if strings.Contains(err.Error(), "closed") {
				return
			}
			continue
		}
		atomic.AddInt64(&master.bytesIn, int64(count+28))
		master.handle(buffer[:count], from)
	}
}

func (master *masterServer) cleanupLoop() {
	for range time.Tick(time.Second) {
		master.cleanup()
	}
}

func (master *masterServer) send(to *net.UDPAddr, text []byte) {
	if count, err := master.connection.WriteToUDP(append(append([]byte{}, outOfBand...), text...), to); err == nil {
		atomic.AddInt64(&master.bytesOut, int64(count+28))
	}
}

// handle: one packet
func (master *masterServer) handle(packet []byte, from *net.UDPAddr) {
	if len(packet) < 5 || !bytes.Equal(packet[:4], outOfBand) || from.IP.To4() == nil {
		return
	}
	text := string(packet[4:])
	command := text
	if end := strings.IndexAny(text, " \n\\"); end >= 0 {
		command = text[:end]
	}
	switch command {
	case "heartbeat":
		master.heartbeat(strings.TrimSpace(text[len(command):]), from)
	case "infoResponse":
		master.infoResponse(text[len(command):], from)
	case "getservers":
		master.getServers(strings.Fields(text[len(command):]), from)
	}
}

// heartbeat: "I am alive" - the master asks for the info of the server
func (master *masterServer) heartbeat(game string, from *net.UDPAddr) {
	if game != gameNameMaster {
		return // Quake III ("QuakeArena-1") and other games
	}
	key := from.String()
	master.mutex.Lock()
	if query := master.pending[key]; query != nil && master.now().Sub(query.sent) < time.Second {
		master.mutex.Unlock()
		return // two heartbeats at once (the end of a server sends two)
	}
	random := make([]byte, 6)
	rand.Read(random)
	query := &masterQuery{challenge: hex.EncodeToString(random), sent: master.now()}
	master.pending[key] = query
	master.mutex.Unlock()
	master.send(from, []byte("getinfo "+query.challenge))
}

// parseInfo: "\key\value\key\value"
func parseInfo(text string) map[string]string {
	info := map[string]string{}
	text = strings.TrimLeft(text, "\n")
	parts := strings.Split(strings.TrimPrefix(text, "\\"), "\\")
	for index := 0; index+1 < len(parts); index += 2 {
		info[parts[index]] = strings.TrimRight(parts[index+1], "\n\x00")
	}
	return info
}

func (master *masterServer) infoResponse(text string, from *net.UDPAddr) {
	info := parseInfo(text)
	key := from.String()
	master.mutex.Lock()
	defer master.mutex.Unlock()
	query := master.pending[key]
	if query == nil || info["challenge"] != query.challenge {
		return // not asked for, or a spoofed answer
	}
	delete(master.pending, key)
	protocol, _ := strconv.Atoi(info["protocol"])
	if protocol != gameProtocol || !strings.EqualFold(info["gamename"], gameNameMaster) {
		if master.servers[key] != nil {
			delete(master.servers, key)
		}
		log.Printf("master: %s is not a WALKER server (protocol %s, gamename %q)", key, info["protocol"], info["gamename"])
		return
	}
	server := master.servers[key]
	if server == nil {
		if len(master.servers) >= masterMaxServers {
			return
		}
		server = &gameServer{Address: key, address: from}
		master.servers[key] = server
		log.Printf("master: server %s \"%s\" is listed", key, info["hostname"])
	}
	server.Hostname, server.Map = info["hostname"], info["mapname"]
	server.Clients, _ = strconv.Atoi(info["clients"])
	server.MaxClient, _ = strconv.Atoi(info["sv_maxclients"])
	server.GameType, _ = strconv.Atoi(info["gametype"])
	server.Seen = master.now()
}

// getServers: the list for a client; without "empty" no empty servers, without "full" no
// full ones (as the masters of id)
func (master *masterServer) getServers(arguments []string, from *net.UDPAddr) {
	if len(arguments) < 1 {
		return
	}
	protocol, _ := strconv.Atoi(arguments[0])
	withEmpty, withFull := false, false
	for _, word := range arguments[1:] {
		withEmpty = withEmpty || word == "empty"
		withFull = withFull || word == "full"
	}
	host := from.IP.String()
	master.mutex.Lock()
	now := master.now()
	recent := master.queries[host][:0]
	for _, moment := range master.queries[host] {
		if now.Sub(moment) < 10*time.Second {
			recent = append(recent, moment)
		}
	}
	if len(recent) >= masterQueryLimit {
		master.queries[host] = recent
		master.mutex.Unlock()
		return
	}
	master.queries[host] = append(recent, now)
	addresses := []*net.UDPAddr{}
	if protocol == gameProtocol {
		for _, server := range master.servers {
			if (server.Clients == 0 && !withEmpty) || (server.MaxClient > 0 && server.Clients >= server.MaxClient && !withFull) {
				continue
			}
			addresses = append(addresses, server.address)
		}
	}
	master.mutex.Unlock()
	for _, packet := range serversPackets(addresses) {
		master.send(from, packet)
	}
}

// serversPackets: getserversResponse packets, the last one ends with EOT
func serversPackets(addresses []*net.UDPAddr) [][]byte {
	packets := [][]byte{}
	for start := 0; start == 0 || start < len(addresses); start += masterPerPacket {
		var packet bytes.Buffer
		packet.WriteString("getserversResponse")
		end := start + masterPerPacket
		if end > len(addresses) {
			end = len(addresses)
		}
		for _, address := range addresses[start:end] {
			packet.WriteByte('\\')
			packet.Write(address.IP.To4())
			binary.Write(&packet, binary.BigEndian, uint16(address.Port))
		}
		if end == len(addresses) {
			packet.WriteString("\\EOT\x00\x00\x00")
		}
		packets = append(packets, packet.Bytes())
		if end == len(addresses) {
			break
		}
	}
	return packets
}

// cleanup: servers silent after a heartbeat leave at once, the others after 15 minutes
func (master *masterServer) cleanup() {
	master.mutex.Lock()
	defer master.mutex.Unlock()
	now := master.now()
	for key, query := range master.pending {
		if now.Sub(query.sent) > masterAnswerWait {
			delete(master.pending, key)
			if server := master.servers[key]; server != nil {
				delete(master.servers, key)
				log.Printf("master: server %s \"%s\" did not answer - out of the list", key, server.Hostname)
			}
		}
	}
	for key, server := range master.servers {
		if now.Sub(server.Seen) > masterServerLife {
			delete(master.servers, key)
			log.Printf("master: server %s \"%s\" silent for %v - out of the list", key, server.Hostname, masterServerLife)
		}
	}
	for host, moments := range master.queries {
		if len(moments) == 0 || now.Sub(moments[len(moments)-1]) > time.Minute {
			delete(master.queries, host)
		}
	}
}

// list: the servers for GET /servers
func (master *masterServer) list() []gameServer {
	master.mutex.Lock()
	defer master.mutex.Unlock()
	servers := make([]gameServer, 0, len(master.servers))
	for _, server := range master.servers {
		servers = append(servers, *server)
	}
	sort.Slice(servers, func(left, right int) bool { return servers[left].Address < servers[right].Address })
	return servers
}

// handleServers: GET /servers - the list of the master (JSON), for checks
func (master *masterServer) handleServers(writer http.ResponseWriter, request *http.Request) {
	servers := master.list()
	writeJSON(writer, http.StatusOK, map[string]interface{}{"protocol": gameProtocol, "gamename": gameNameMaster,
		"servers": servers, "count": len(servers)})
}
