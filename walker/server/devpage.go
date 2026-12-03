// The test page (dev_page 1): http://127.0.0.1:8080/dev - forms for the requests of
// the service, to try registration, the code from the letter, login and password
// reset in a browser before the game has its own windows (stage 5). Plain
// XMLHttpRequest - works in old browsers too. Keep dev_page 0 on a public server.
//
// This file is part of WALKER (GPL v2, see COPYING.txt).
package main

import "net/http"

const devPage = `<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>WALKER account server - test page</title>
<style>
body { font-family: Verdana, sans-serif; font-size: 14px; background: #1b1d20; color: #ddd; margin: 20px; }
h1 { font-size: 18px; color: #f0a030; } h2 { font-size: 15px; color: #f0a030; margin: 18px 0 6px; }
input { width: 240px; padding: 3px; margin: 2px 0; background: #2a2d31; color: #eee; border: 1px solid #555; }
button { padding: 4px 12px; margin: 4px 0; background: #f0a030; border: 0; color: #111; cursor: pointer; }
.block { border: 1px solid #444; padding: 8px 12px; margin: 8px 0; max-width: 560px; }
pre { background: #111; padding: 8px; white-space: pre-wrap; word-break: break-all; max-width: 760px; }
label { display: inline-block; width: 110px; }
</style></head><body>
<h1>WALKER - сервер аккаунтов, тестовая страница</h1>
<p>Для проверки регистрации до окон в игре. Ответы сервиса - внизу.</p>

<div class="block"><h2>1. Регистрация</h2>
<label>Почта</label><input id="regEmail"><br>
<label>Ник</label><input id="regNick"> (латиница, цифры, - и _, 3-16)<br>
<label>Пароль</label><input id="regPassword" type="password"> (8-72 символа)<br>
<button onclick="send('/auth/register', {email: val('regEmail'), nick: val('regNick'), password: val('regPassword')})">Зарегистрироваться</button>
</div>

<div class="block"><h2>2. Код из письма</h2>
<label>Почта</label><input id="codeEmail"><br>
<label>Код</label><input id="codeValue"><br>
<button onclick="send('/auth/confirm', {email: val('codeEmail'), code: val('codeValue')})">Подтвердить</button>
<button onclick="send('/auth/resend', {email: val('codeEmail')})">Прислать код ещё раз</button>
</div>

<div class="block"><h2>3. Вход</h2>
<label>Почта</label><input id="loginEmail"><br>
<label>Пароль</label><input id="loginPassword" type="password"><br>
<button onclick="send('/auth/login', {email: val('loginEmail'), password: val('loginPassword')})">Войти</button>
<button onclick="call('GET', '/account', null)">Мой аккаунт</button>
<button onclick="call('POST', '/auth/logout', {})">Выйти</button>
</div>

<div class="block"><h2>4. Забыли пароль</h2>
<label>Почта</label><input id="resetEmail"><br>
<button onclick="send('/auth/reset_request', {email: val('resetEmail')})">Прислать код</button><br>
<label>Код</label><input id="resetCode"><br>
<label>Новый пароль</label><input id="resetPassword" type="password"><br>
<button onclick="send('/auth/reset', {email: val('resetEmail'), code: val('resetCode'), password: val('resetPassword')})">Сменить пароль</button>
</div>

<p>Сессия: <span id="session">нет</span></p>
<pre id="output"></pre>
<script>
var token = '';
function val(id) { return document.getElementById(id).value; }
function show(text) { document.getElementById('output').innerHTML = text.replace(/</g, '&lt;') + '\n\n' + document.getElementById('output').innerHTML; }
function send(path, body) { call('POST', path, body); }
function call(method, path, body) {
	var request = new XMLHttpRequest();
	request.open(method, path, true);
	request.setRequestHeader('Content-Type', 'application/json');
	if (token) { request.setRequestHeader('Authorization', 'Bearer ' + token); }
	request.onreadystatechange = function () {
		if (request.readyState != 4) { return; }
		var answer = null;
		try { answer = JSON.parse(request.responseText); } catch (failure) {}
		if (answer && answer.token) { token = answer.token; document.getElementById('session').innerHTML = 'есть (' + answer.account.nick + ')'; }
		if (path == '/auth/logout' && request.status == 200) { token = ''; document.getElementById('session').innerHTML = 'нет'; }
		show(method + ' ' + path + ' -> ' + request.status + '\n' + request.responseText);
	};
	request.send(body ? JSON.stringify(body) : null);
}
</script>
</body></html>`

func handleDevPage(writer http.ResponseWriter, request *http.Request) {
	writer.Header().Set("Content-Type", "text/html; charset=utf-8")
	writer.Write([]byte(devPage))
}
