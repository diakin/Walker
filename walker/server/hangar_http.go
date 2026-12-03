// The requests of the hangar (stage 4, 03.12.2026); all with Authorization: Bearer <token>.
//
//	GET  /catalog                         -> the catalog (robots, weapons, prices, upgrades)
//	GET  /hangar                          -> {account, hangar, revision, server_time}
//	GET  /ledger                          -> the last 100 changes of credits and points
//	POST /hangar/buy_robot   {revision, type}
//	POST /hangar/buy_weapon  {revision, type[, bay, slot]}
//	POST /hangar/mount       {revision, bay, slot, weapon}      weapon -1: empty the slot
//	POST /hangar/swap_stored {revision, stored[, bay]}
//	POST /hangar/upgrade     {revision, target: robot, bay | target: weapon, weapon}
//	POST /hangar/sell        {revision, target: robot, bay | target: weapon, weapon}
//	POST /hangar/paint       {revision, bay[, paint][, color]}
//
// Indices count from 0. An operation answers as GET /hangar plus "message". With
// ?format=acc the hangar comes as the .acc file of the game with the lines "revision"
// and "serverTime" at the end (errors stay JSON). A revision other than the current
// one: 409 stale - the game takes the hangar again.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import (
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
)

type hangarService struct {
	auth     *authService
	catalog  *Catalog
	shopFree bool // shop_free 1: robots of the shop cost nothing (ui_shopFree of the game)
}

type hangarOperation func(state *hangarState, input *hangarRequest) error

func (service *hangarService) register(mux *http.ServeMux) {
	mux.HandleFunc("/catalog", service.handleCatalog)
	mux.HandleFunc("/hangar", service.handleHangar)
	mux.HandleFunc("/ledger", service.handleLedger)
	operations := map[string]hangarOperation{
		"buy_robot":   func(state *hangarState, input *hangarRequest) error { return state.buyRobot(input, service.shopFree) },
		"buy_weapon":  (*hangarState).buyWeapon,
		"mount":       (*hangarState).mount,
		"swap_stored": (*hangarState).swapStored,
		"upgrade":     (*hangarState).upgrade,
		"sell":        (*hangarState).sell,
		"paint":       (*hangarState).paint,
	}
	for name, operation := range operations {
		mux.HandleFunc("/hangar/"+name, service.operationHandler(name, operation))
	}
}

func (service *hangarService) handleCatalog(writer http.ResponseWriter, request *http.Request) {
	writer.Header().Set("Content-Type", "application/json; charset=utf-8")
	writer.Write(catalogJSON)
}

// prepare: what every reading of a hangar does first - the upgrades whose time is up,
// and the first robot of a pilot (Account_New: K7 with its weapons)
func (service *hangarService) prepare(state *hangarState) hangarChange {
	change := hangarSame
	if state.finishUpgrades() {
		change = hangarQuiet
	}
	if len(state.hangar.Robots) == 0 && len(state.hangar.Stored) == 0 {
		state.hangar.Robots = append(state.hangar.Robots, state.newRobot(state.catalog.robotByID[startRobot]))
		change = hangarQuiet
	}
	return change
}

// run: the account of the session and its hangar, prepared, then the operation (nil for a reading)
func (service *hangarService) run(request *http.Request, name string, input *hangarRequest, operation hangarOperation) (*hangarState, error) {
	account, err := service.auth.sessionAccount(request)
	if err != nil {
		return nil, err
	}
	state := &hangarState{catalog: service.catalog, now: service.auth.now().Unix()}
	ledgerName := name
	if input != nil && input.Type != "" {
		ledgerName += " " + input.Type
	} else if input != nil && input.Target != "" {
		ledgerName += " " + input.Target
	}
	account, hangar, err := service.auth.store.WithHangar(account.ID, state.now, ledgerName,
		func(account *Account, hangar *Hangar) (hangarChange, error) {
			state.account, state.hangar = account, hangar
			change := service.prepare(state)
			if operation == nil {
				return change, nil
			}
			if input.Revision != account.Revision {
				return hangarSame, newAuthError(http.StatusConflict, "stale", fmt.Sprintf("the hangar has changed (revision %d), take it again", account.Revision))
			}
			if err := operation(state, input); err != nil {
				return hangarSame, err
			}
			return hangarOperated, nil
		})
	if err != nil {
		return nil, err
	}
	state.account, state.hangar = account, hangar
	return state, nil
}

func (service *hangarService) answer(writer http.ResponseWriter, request *http.Request, state *hangarState) {
	if request.URL.Query().Get("format") == "acc" {
		writer.Header().Set("Content-Type", "text/plain; charset=utf-8")
		writer.WriteHeader(http.StatusOK)
		io.WriteString(writer, state.accText(state.account.Revision))
		return
	}
	answer := map[string]interface{}{"account": state.account, "hangar": state.hangar,
		"revision": state.account.Revision, "server_time": state.now}
	if state.message != "" {
		answer["message"] = state.message
	}
	writeJSON(writer, http.StatusOK, answer)
}

func (service *hangarService) handleHangar(writer http.ResponseWriter, request *http.Request) {
	if request.Method != http.MethodGet {
		writeError(writer, newAuthError(http.StatusMethodNotAllowed, "method", "GET only"))
		return
	}
	state, err := service.run(request, "read", nil, nil)
	if err != nil {
		writeError(writer, err)
		return
	}
	service.answer(writer, request, state)
}

func (service *hangarService) handleLedger(writer http.ResponseWriter, request *http.Request) {
	account, err := service.auth.sessionAccount(request)
	if err != nil {
		writeError(writer, err)
		return
	}
	lines, err := service.auth.store.Ledger(account.ID, 100)
	if err != nil {
		writeError(writer, err)
		return
	}
	writeJSON(writer, http.StatusOK, map[string]interface{}{"ledger": lines})
}

func (service *hangarService) operationHandler(name string, operation hangarOperation) http.HandlerFunc {
	return func(writer http.ResponseWriter, request *http.Request) {
		if request.Method != http.MethodPost {
			writeError(writer, newAuthError(http.StatusMethodNotAllowed, "method", "POST only"))
			return
		}
		input := newHangarRequest()
		decoder := json.NewDecoder(http.MaxBytesReader(writer, request.Body, 4096))
		if err := decoder.Decode(input); err != nil {
			writeError(writer, newAuthError(http.StatusBadRequest, "bad_request", "the body must be JSON"))
			return
		}
		if input.Revision <= 0 {
			writeError(writer, newAuthError(http.StatusBadRequest, "no_revision", "revision: the one of the last answer"))
			return
		}
		state, err := service.run(request, name, input, operation)
		if err != nil {
			writeError(writer, err)
			return
		}
		log.Printf("hangar %s: %s %s", state.account.Nick, name, state.message)
		service.answer(writer, request, state)
	}
}
