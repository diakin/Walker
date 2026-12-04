// Tests of the master of WALKER servers (04.12.2026): a server that answers, a Quake III
// server, a server going down, the list for a client, the constants of qcommon.h.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"bytes"
	"net"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
	"time"
)

func TestMasterConstants(test *testing.T) {
	source, err := os.ReadFile(filepath.Join("..", "..", "code", "qcommon", "qcommon.h"))
	if err != nil {
		test.Skipf("no sources of the game: %v", err)
	}
	protocol := regexp.MustCompile(`(?m)^#define\s+PROTOCOL_VERSION\s+(\d+)`).FindSubmatch(source)
	name := regexp.MustCompile(`(?m)^#define\s+GAMENAME_FOR_MASTER\s+"([^"]+)"`).FindSubmatch(source)
	if protocol == nil || string(protocol[1]) != "87" || gameProtocol != 87 {
		test.Fatalf("PROTOCOL_VERSION %q, the master has %d", protocol, gameProtocol)
	}
	if name == nil || string(name[1]) != gameNameMaster {
		test.Fatalf("GAMENAME_FOR_MASTER %q, the master has %s", name, gameNameMaster)
	}
}

// udpPeer: a game server or a client of the test
type udpPeer struct {
	connection *net.UDPConn
}

func newPeer(test *testing.T) *udpPeer {
	connection, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		test.Fatal(err)
	}
	test.Cleanup(func() { connection.Close() })
	return &udpPeer{connection: connection}
}

func (peer *udpPeer) send(test *testing.T, to net.Addr, text string) {
	if _, err := peer.connection.WriteTo(append(append([]byte{}, outOfBand...), text...), to); err != nil {
		test.Fatal(err)
	}
}

// read: the next packet without 0xFFFFFFFF, "" after the wait
func (peer *udpPeer) read(wait time.Duration) string {
	buffer := make([]byte, 4096)
	peer.connection.SetReadDeadline(time.Now().Add(wait))
	count, _, err := peer.connection.ReadFrom(buffer)
	if err != nil || count < 4 {
		return ""
	}
	return string(buffer[4:count])
}

// listOf: the addresses of a getserversResponse
func listOf(test *testing.T, packet string) []string {
	if !strings.HasPrefix(packet, "getserversResponse") || !strings.HasSuffix(packet, "\\EOT\x00\x00\x00") {
		test.Fatalf("not a getserversResponse: %q", packet)
	}
	body := []byte(strings.TrimSuffix(strings.TrimPrefix(packet, "getserversResponse"), "\\EOT\x00\x00\x00"))
	addresses := []string{}
	for len(body) >= 7 && body[0] == '\\' {
		address := &net.UDPAddr{IP: net.IP(body[1:5]), Port: int(body[5])<<8 | int(body[6])}
		addresses = append(addresses, address.String())
		body = body[7:]
	}
	return addresses
}

func TestMaster(test *testing.T) {
	connection, err := net.ListenUDP("udp4", &net.UDPAddr{IP: net.IPv4(127, 0, 0, 1)})
	if err != nil {
		test.Fatal(err)
	}
	clock := time.Date(2026, 12, 4, 12, 0, 0, 0, time.UTC)
	master := newMaster(connection, func() time.Time { return clock })
	go master.readLoop()
	defer connection.Close()
	masterAddress := connection.LocalAddr()

	walker, quake, client := newPeer(test), newPeer(test), newPeer(test)
	answer := func(server *udpPeer, extra string) {
		query := server.read(2 * time.Second)
		if !strings.HasPrefix(query, "getinfo ") {
			test.Fatalf("no getinfo: %q", query)
		}
		server.send(test, masterAddress, "infoResponse\n\\challenge\\"+strings.TrimPrefix(query, "getinfo ")+extra)
	}
	list := func(arguments string) []string {
		client.send(test, masterAddress, "getservers "+arguments)
		return listOf(test, client.read(2*time.Second))
	}

	// a WALKER server with one player; a Quake III server heartbeats as QuakeArena-1 and is not asked
	walker.send(test, masterAddress, "heartbeat WALKER\n")
	answer(walker, "\\protocol\\87\\gamename\\WALKER\\hostname\\Test\\mapname\\wk_site\\clients\\1\\sv_maxclients\\8")
	quake.send(test, masterAddress, "heartbeat QuakeArena-1\n")
	if packet := quake.read(300 * time.Millisecond); packet != "" {
		test.Fatalf("a Quake III server was asked: %q", packet)
	}
	time.Sleep(100 * time.Millisecond)
	if servers := list("87"); len(servers) != 1 || servers[0] != walker.connection.LocalAddr().String() {
		test.Fatalf("list: %v", servers)
	}
	if servers := list("68 empty full"); len(servers) != 0 {
		test.Fatalf("protocol 68 gets: %v", servers)
	}

	// a server of another game that heartbeats as WALKER, but answers with protocol 68
	quake.send(test, masterAddress, "heartbeat WALKER\n")
	answer(quake, "\\protocol\\68\\gamename\\Quake3Arena\\clients\\3\\sv_maxclients\\8")
	// an answer with a wrong challenge is ignored
	walker.send(test, masterAddress, "infoResponse\n\\challenge\\nothing\\protocol\\87\\gamename\\WALKER\\clients\\0")
	time.Sleep(100 * time.Millisecond)
	if servers := list("87 empty"); len(servers) != 1 {
		test.Fatalf("list after the other game: %v", servers)
	}

	// an empty server is listed for "empty" only
	walker.send(test, masterAddress, "heartbeat WALKER\n")
	answer(walker, "\\protocol\\87\\gamename\\WALKER\\clients\\0\\sv_maxclients\\8")
	time.Sleep(100 * time.Millisecond)
	if servers := list("87"); len(servers) != 0 {
		test.Fatalf("an empty server without \"empty\": %v", servers)
	}
	if servers := list("87 empty"); len(servers) != 1 {
		test.Fatalf("an empty server with \"empty\": %v", servers)
	}

	// going down: a heartbeat without an answer - out of the list after the wait
	clock = clock.Add(2 * time.Second)
	walker.send(test, masterAddress, "heartbeat WALKER\n")
	walker.read(2 * time.Second)
	clock = clock.Add(masterAnswerWait + time.Second)
	master.cleanup()
	if servers := list("87 empty full"); len(servers) != 0 {
		test.Fatalf("a server that went down: %v", servers)
	}
}

func TestServersPackets(test *testing.T) {
	addresses := []*net.UDPAddr{}
	for index := 0; index < masterPerPacket+5; index++ {
		addresses = append(addresses, &net.UDPAddr{IP: net.IPv4(10, 0, byte(index>>8), byte(index)), Port: 27960})
	}
	packets := serversPackets(addresses)
	if len(packets) != 2 || bytes.HasSuffix(packets[0], []byte("EOT\x00\x00\x00")) || !bytes.HasSuffix(packets[1], []byte("EOT\x00\x00\x00")) {
		test.Fatalf("%d packets", len(packets))
	}
	if empty := serversPackets(nil); len(empty) != 1 || string(empty[0]) != "getserversResponse\\EOT\x00\x00\x00" {
		test.Fatalf("empty list: %q", empty)
	}
}
