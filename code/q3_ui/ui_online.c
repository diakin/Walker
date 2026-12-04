/*
===========================================================================
WALKER (03.12.2026, stage 5): the account server (walker/server) in the menu.

- requests through the engine (trap_HTTP_Request, client/cl_http.c), one at a time; the
  answer is taken every frame (UI_OnlineFrame, from UI_Refresh) and goes to a callback;
- the window of the account server: log in, register, the code from the letter, a new
  password. The session of this run is ui_onlineSession (the menu restarts after every
  battle, the cvar stays); "remember me" keeps it in ui_onlineToken (q3config.cfg) with
  ui_onlineMode 1 for the next start. The password is not kept;
- an account of the server: its hangar comes in the .acc format (GET /hangar?format=acc)
  and becomes uiAccount (UI_AccountSetOnline); the actions of the hangar go to the server
  (UI_OnlineHangar), the answer replaces the account.

Server address: ui_accountServer ("http://127.0.0.1:8080"). Plan and requests:
walker/docs/account_server_plan.md, DEVELOPMENT.md section 18.

This file is part of WALKER (GPL v2, see COPYING.txt).
===========================================================================
*/

#include "ui_local.h"

#define ONLINE_ANSWER_SIZE	32768

typedef void ( *onlineDone_t )( int status, char *answer );

typedef struct {
	int				request;		// of trap_HTTP_Request, -1 none
	onlineDone_t	done;
	char			answer[ONLINE_ANSWER_SIZE];
	char			*hangarMessage;	// where the hangar shows what the server said
	int				hangarMessageSize;
} onlineState_t;

static onlineState_t	online;

/*
===============================================================================

REQUESTS

===============================================================================
*/

/*
=================
UI_OnlineInit
=================
*/
void UI_OnlineInit( void ) {
	memset( &online, 0, sizeof( online ) );
	online.request = -1;
}

qboolean UI_OnlineBusy( void ) {
	return online.request >= 0;
}

/*
=================
Online_Send

path "/auth/login"; body JSON or ""; with the token of the session when withToken. qfalse:
another request is running or the engine refused (the callback is not called then)
=================
*/
static qboolean Online_Send( const char *method, const char *path, const char *body, qboolean withToken, onlineDone_t done ) {
	char	url[256];
	char	server[192];
	char	headers[256];
	char	token[128];
	int		length;

	if ( online.request >= 0 ) {
		return qfalse;
	}
	trap_Cvar_VariableStringBuffer( "ui_accountServer", server, sizeof( server ) );
	length = strlen( server );
	while ( length > 0 && server[length - 1] == '/' ) {
		server[--length] = 0;
	}
	Com_sprintf( url, sizeof( url ), "%s%s", server, path );
	headers[0] = 0;
	if ( withToken ) {
		trap_Cvar_VariableStringBuffer( "ui_onlineSession", token, sizeof( token ) );
		Com_sprintf( headers, sizeof( headers ), "Authorization: Bearer %s\r\n", token );
	}
	online.request = trap_HTTP_Request( method, url, body, headers );
	if ( online.request < 0 ) {
		return qfalse;
	}
	online.done = done;
	return qtrue;
}

/*
=================
UI_OnlineFrame

every frame: the answer of the running request goes to its callback
=================
*/
void UI_OnlineFrame( void ) {
	int				status;
	onlineDone_t	done;

	if ( online.request < 0 ) {
		return;
	}
	status = trap_HTTP_Result( online.request, online.answer, sizeof( online.answer ) );
	if ( status == -2 ) {
		return;		// still waiting
	}
	online.request = -1;
	done = online.done;
	online.done = NULL;
	if ( status == -3 ) {
		status = -1;		// the request was lost (the menu was restarted)
		online.answer[0] = 0;
	}
	if ( done ) {
		done( status, online.answer );
	}
}

/*
=================
Online_JsonValue

the value of "key" in a flat JSON object: a string (\" \\ \n \t \uXXXX - not latin: '?') or
a number / true / false as it is. qfalse: no such key
=================
*/
static qboolean Online_JsonValue( const char *json, const char *key, char *out, int size ) {
	char		pattern[64];
	const char	*cursor;
	int			length = 0;

	out[0] = 0;
	Com_sprintf( pattern, sizeof( pattern ), "\"%s\"", key );
	cursor = strstr( json, pattern );
	if ( !cursor ) {
		return qfalse;
	}
	cursor += strlen( pattern );
	while ( *cursor == ' ' || *cursor == ':' || *cursor == '\t' || *cursor == '\r' || *cursor == '\n' ) {
		cursor++;
	}
	if ( *cursor != '"' ) {
		while ( *cursor && *cursor != ',' && *cursor != '}' && *cursor != ' ' && length < size - 1 ) {
			out[length++] = *cursor++;
		}
		out[length] = 0;
		return qtrue;
	}
	cursor++;
	while ( *cursor && *cursor != '"' && length < size - 1 ) {
		char	letter = *cursor++;
		if ( letter == '\\' && *cursor ) {
			letter = *cursor++;
			if ( letter == 'n' || letter == 't' || letter == 'r' ) {
				letter = ' ';
			} else if ( letter == 'u' ) {
				int		digits;
				for ( digits = 0; digits < 4 && *cursor; digits++ ) {
					cursor++;
				}
				letter = '?';
			}
		}
		out[length++] = letter;
	}
	out[length] = 0;
	return qtrue;
}

/*
=================
Online_JsonEscape

text for a string of a JSON body: quotes and backslashes escaped, control characters dropped
=================
*/
static void Online_JsonEscape( const char *text, char *out, int size ) {
	int		length = 0;

	while ( *text && length < size - 2 ) {
		unsigned char	letter = *text++;
		if ( letter < 32 ) {
			continue;
		}
		if ( letter == '"' || letter == '\\' ) {
			out[length++] = '\\';
		}
		out[length++] = letter;
	}
	out[length] = 0;
}

/*
=================
Online_ErrorText

what to show for a failed request
=================
*/
static void Online_ErrorText( int status, const char *answer, char *out, int size ) {
	char	server[192];

	if ( status < 0 ) {
		trap_Cvar_VariableStringBuffer( "ui_accountServer", server, sizeof( server ) );
		Com_sprintf( out, size, "No answer from the account server %s", server );
		return;
	}
	if ( !Online_JsonValue( answer, "message", out, size ) || !out[0] ) {
		Com_sprintf( out, size, "The account server answered %i", status );
	}
}

/*
===============================================================================

THE HANGAR OF AN ACCOUNT OF THE SERVER

===============================================================================
*/

static void Online_HangarRead( int status, char *answer );

/*
=================
Online_HangarDone

the answer of an action of the hangar: the account of the answer, or what went wrong
=================
*/
static void Online_HangarDone( int status, char *answer ) {
	char	text[128];

	if ( status == 200 ) {
		if ( UI_AccountSetOnline( answer ) ) {
			if ( online.hangarMessage ) {
				Q_strncpyz( online.hangarMessage, uiAccount.message, online.hangarMessageSize );
			}
			return;
		}
		Q_strncpyz( text, "The account server sent a broken hangar", sizeof( text ) );
	} else if ( status == 409 ) {
		// the hangar changed on the server (another window, a repeated request): take it again
		Q_strncpyz( text, "The hangar has changed on the server: updated, try again", sizeof( text ) );
		Online_Send( "GET", "/hangar?format=acc", "", qtrue, Online_HangarRead );
	} else if ( status == 401 ) {
		Q_strncpyz( text, "The session has ended: log in again (PILOTS - ACCOUNT SERVER)", sizeof( text ) );
	} else {
		Online_ErrorText( status, answer, text, sizeof( text ) );
	}
	if ( online.hangarMessage ) {
		Q_strncpyz( online.hangarMessage, text, online.hangarMessageSize );
	}
}

static void Online_HangarRead( int status, char *answer ) {
	if ( status == 200 ) {
		UI_AccountSetOnline( answer );
	}
}

/*
=================
UI_OnlineHangar

an action of the hangar (walker/server/hangar_http.go): operation "buy_robot", fields the
JSON fields without braces ("\"type\":\"k7\""). qfalse: a local pilot - the hangar does the
action itself; qtrue: sent to the server (or another one is running), the answer replaces
the account and its text goes into message
=================
*/
qboolean UI_OnlineHangar( const char *operation, const char *fields, char *message, int messageSize ) {
	char	body[512];

	if ( !uiAccount.online ) {
		return qfalse;
	}
	online.hangarMessage = message;
	online.hangarMessageSize = messageSize;
	if ( online.request >= 0 ) {
		Q_strncpyz( message, "Waiting for the account server...", messageSize );
		return qtrue;
	}
	Com_sprintf( body, sizeof( body ), "{\"revision\":%i%s%s}", uiAccount.revision, fields[0] ? "," : "", fields );
	if ( !Online_Send( "POST", va( "/hangar/%s?format=acc", operation ), body, qtrue, Online_HangarDone ) ) {
		Q_strncpyz( message, "The request could not be sent (ui_accountServer: http://host:port)", messageSize );
		return qtrue;
	}
	message[0] = 0;
	return qtrue;
}

/*
===============================================================================

THE SESSION

===============================================================================
*/

/*
=================
Online_ResumeDone, UI_OnlineResume

at the start: the hangar of the remembered session; without an answer or with an ended
session - the local pilot of the last time (or the menu of pilots)
=================
*/
static void Online_ResumeDone( int status, char *answer ) {
	if ( status == 200 && UI_AccountSetOnline( answer ) ) {
		return;
	}
	Com_Printf( "Account server: %s - the local pilot\n", status < 0 ? "no answer" : va( "answer %i", status ) );
	trap_Cvar_Set( "ui_onlineSession", "" );
	if ( status == 401 || status == 403 ) {
		// the session has ended (or the account is blocked): a login is needed
		trap_Cvar_Set( "ui_onlineToken", "" );
		trap_Cvar_Set( "ui_onlineMode", "0" );
	} else {
		// no answer: the remembered session is tried again at the next start, not in this run
		trap_Cvar_Set( "ui_onlineTried", "1" );
	}
	UI_AccountEnsure();
	Q_strncpyz( uiAccount.lastBattle, status == 401 ? "The session of the account server has ended: log in again (PILOTS)" :
		"The account server did not answer: a local pilot flies", sizeof( uiAccount.lastBattle ) );
}

/*
=================
UI_OnlineWanted

the pilot of the account server should fly: a session of this run, or a remembered one
=================
*/
qboolean UI_OnlineWanted( void ) {
	if ( UI_Cvar_VariableString( "ui_onlineSession" )[0] ) {
		return qtrue;
	}
	if ( trap_Cvar_VariableValue( "ui_onlineMode" ) && UI_Cvar_VariableString( "ui_onlineToken" )[0] &&
		!trap_Cvar_VariableValue( "ui_onlineTried" ) ) {
		trap_Cvar_Set( "ui_onlineSession", UI_Cvar_VariableString( "ui_onlineToken" ) );
		return qtrue;
	}
	return qfalse;
}

void UI_OnlineResume( void ) {
	if ( UI_OnlineBusy() ) {
		return;		// the answer of the first call is awaited
	}
	if ( !Online_Send( "GET", "/hangar?format=acc", "", qtrue, Online_ResumeDone ) ) {
		trap_Cvar_Set( "ui_onlineSession", "" );
		trap_Cvar_Set( "ui_onlineMode", "0" );
		UI_AccountEnsure();
	}
}

/*
=================
UI_OnlineLogout

closes the session on the server (the answer is not awaited) and returns to the local pilot
=================
*/
static void Online_LogoutDone( int status, char *answer ) {
}

void UI_OnlineLogout( void ) {
	if ( UI_Cvar_VariableString( "ui_onlineSession" )[0] ) {
		Online_Send( "POST", "/auth/logout", "", qtrue, Online_LogoutDone );
	}
	trap_Cvar_Set( "ui_onlineSession", "" );
	trap_Cvar_Set( "ui_onlineToken", "" );
	trap_Cvar_Set( "ui_onlineMode", "0" );
	memset( &uiAccount, 0, sizeof( uiAccount ) );
	UI_AccountEnsure();		// the local pilot of the last time, or the menu of pilots
}

/*
===============================================================================

THE WINDOW OF THE ACCOUNT SERVER

===============================================================================
*/

enum {
	MODE_LOGIN,
	MODE_REGISTER,
	MODE_CONFIRM,		// the code of the registration
	MODE_FORGOT,		// the e-mail for a new password
	MODE_RESET,			// the code and the new password
	MODE_SESSION		// logged in: who, log out
};

enum {
	FIELD_SERVER,
	FIELD_EMAIL,
	FIELD_NICK,
	FIELD_PASSWORD,
	FIELD_PASSWORD2,
	FIELD_CODE,
	FIELD_COUNT
};

#define ID_FIELD0			10
#define ID_MAIN				30		// the main action of the mode
#define ID_SECOND			31
#define ID_THIRD			32
#define ID_REMEMBER			33
#define ID_BACK				34
#define ID_SHOWPASSWORD		35		// 04.12.2026: the passwords as typed, not as '*'

#define OPANEL_X			140
#define OPANEL_Y			40
#define OPANEL_W			360
#define OPANEL_H			380
#define OPANEL_PAD			12
#define FIELD_X				( OPANEL_X + 130 )
#define FIELD_W				( OPANEL_W - 130 - OPANEL_PAD )
#define ROW_STEP			30
#define ROWS_Y				( OPANEL_Y + 56 )

typedef struct {
	menubitmap_s	item;			// first: the menu code sees a bitmap item
	char			label[64];
	qboolean		strong;
	qboolean		checked;		// a check box (REMEMBER)
	qboolean		checkBox;
} onlineButton_t;

typedef struct {
	menuframework_s	menu;
	menufield_s		fields[FIELD_COUNT];
	onlineButton_t	main;
	onlineButton_t	second;
	onlineButton_t	third;
	onlineButton_t	showPassword;
	onlineButton_t	remember;
	onlineButton_t	back;

	int				mode;
	int				fieldRow[FIELD_COUNT];		// -1: not in this mode
	char			message[160];
	qboolean		messageGood;		// green: done; red: an error
	char			email[96];			// of the registration or the reset
} onlineMenu_t;

static onlineMenu_t	onlineMenu;

static const char *onlineFieldLabels[FIELD_COUNT] = {
	"SERVER", "E-MAIL", "NICK", "PASSWORD", "PASSWORD AGAIN", "CODE"
};

static vec4_t onlineDimColor = { 0.55f, 0.62f, 0.66f, 1.00f };
static vec4_t onlineTextColor = { 0.88f, 0.90f, 0.92f, 1.00f };
static vec4_t onlineAccentColor = { 1.00f, 0.55f, 0.15f, 1.00f };
static vec4_t onlinePanelColor = { 0.0f, 0.0f, 0.0f, 0.65f };
static vec4_t onlineBarColor = { 0.0f, 0.0f, 0.0f, 0.70f };
static vec4_t onlineRuleColor = { 0.55f, 0.62f, 0.66f, 0.35f };
static vec4_t onlineButtonColor = { 0.06f, 0.08f, 0.10f, 0.85f };
static vec4_t onlineFocusColor = { 0.30f, 0.15f, 0.04f, 0.90f };
static vec4_t onlineMarkedColor = { 0.16f, 0.10f, 0.04f, 0.90f };
static vec4_t onlineBorderColor = { 0.40f, 0.46f, 0.50f, 1.0f };
static vec4_t onlineGoodColor = { 0.45f, 0.85f, 0.45f, 1.0f };

static void OnlineMenu_SetMode( int mode );

static const char *OnlineMenu_Field( int field ) {
	return onlineMenu.fields[field].field.buffer;
}

static void OnlineMenu_Message( const char *text, qboolean good ) {
	Q_strncpyz( onlineMenu.message, text, sizeof( onlineMenu.message ) );
	onlineMenu.messageGood = good;
}

/*
=================
OnlineMenu_Failed

a failed request: its text in red
=================
*/
static void OnlineMenu_Failed( int status, const char *answer ) {
	char	text[160];

	Online_ErrorText( status, answer, text, sizeof( text ) );
	OnlineMenu_Message( text, qfalse );
}

/*
=================
OnlineMenu_HangarDone

after a login, a confirmation or a new password: the hangar of the account; the window
closes, the pilot of the server flies
=================
*/
static void OnlineMenu_HangarDone( int status, char *answer ) {
	if ( status != 200 || !UI_AccountSetOnline( answer ) ) {
		OnlineMenu_Failed( status, answer );
		return;
	}
	// remembered: the next start logs in by itself
	trap_Cvar_Set( "ui_onlineToken", onlineMenu.remember.checked ? UI_Cvar_VariableString( "ui_onlineSession" ) : "" );
	trap_Cvar_Set( "ui_onlineMode", onlineMenu.remember.checked ? "1" : "0" );
	trap_Cvar_Set( "ui_onlineTried", "0" );
	if ( uis.activemenu == &onlineMenu.menu ) {
		UI_PopMenu();
	}
	// the menu of pilots under it: back to the main menu
	if ( uis.menusp > 1 ) {
		UI_PopMenu();
	}
}

/*
=================
OnlineMenu_SessionDone

an answer with {token, account}: the session is kept, the hangar is taken
=================
*/
static void OnlineMenu_SessionDone( int status, char *answer ) {
	char	token[128];

	if ( status != 200 || !Online_JsonValue( answer, "token", token, sizeof( token ) ) || !token[0] ) {
		OnlineMenu_Failed( status, answer );
		return;
	}
	trap_Cvar_Set( "ui_onlineSession", token );
	trap_Cvar_Set( "ui_onlineEmail", onlineMenu.email );
	OnlineMenu_Message( "Taking the hangar...", qtrue );
	if ( !Online_Send( "GET", "/hangar?format=acc", "", qtrue, OnlineMenu_HangarDone ) ) {
		OnlineMenu_Message( "The request could not be sent", qfalse );
	}
}

static void OnlineMenu_RegisterDone( int status, char *answer ) {
	if ( status != 200 ) {
		OnlineMenu_Failed( status, answer );
		return;
	}
	OnlineMenu_SetMode( MODE_CONFIRM );
	OnlineMenu_Message( va( "A code was sent to %s", onlineMenu.email ), qtrue );
}

static void OnlineMenu_CodeSent( int status, char *answer ) {
	if ( status != 200 ) {
		OnlineMenu_Failed( status, answer );
		return;
	}
	if ( onlineMenu.mode == MODE_CONFIRM ) {
		OnlineMenu_Message( va( "A new code was sent to %s", onlineMenu.email ), qtrue );
		return;
	}
	OnlineMenu_SetMode( MODE_RESET );
	// the reset answers the same for any address: no word whether it exists
	OnlineMenu_Message( va( "If %s is registered, a code was sent there", onlineMenu.email ), qtrue );
}

/*
=================
OnlineMenu_Send

a request of the window, with the check that no other one runs
=================
*/
static void OnlineMenu_Send( const char *path, const char *body, onlineDone_t done ) {
	if ( UI_OnlineBusy() ) {
		OnlineMenu_Message( "Waiting for the account server...", qtrue );
		return;
	}
	// the server address of the field, for this and later requests
	if ( OnlineMenu_Field( FIELD_SERVER )[0] ) {
		trap_Cvar_Set( "ui_accountServer", OnlineMenu_Field( FIELD_SERVER ) );
	}
	if ( !Online_Send( "POST", path, body, qfalse, done ) ) {
		OnlineMenu_Message( "The request could not be sent: the server address must be http://host:port", qfalse );
		return;
	}
	OnlineMenu_Message( "Waiting for the account server...", qtrue );
}

/*
=================
OnlineMenu_Main, OnlineMenu_Second, OnlineMenu_Third

the buttons of a mode
=================
*/
static void OnlineMenu_Main( void ) {
	char	email[192], nick[64], password[192], code[32];

	Online_JsonEscape( OnlineMenu_Field( FIELD_EMAIL ), email, sizeof( email ) );
	Online_JsonEscape( OnlineMenu_Field( FIELD_NICK ), nick, sizeof( nick ) );
	Online_JsonEscape( OnlineMenu_Field( FIELD_PASSWORD ), password, sizeof( password ) );
	Online_JsonEscape( OnlineMenu_Field( FIELD_CODE ), code, sizeof( code ) );
	if ( onlineMenu.mode == MODE_LOGIN || onlineMenu.mode == MODE_REGISTER || onlineMenu.mode == MODE_FORGOT ) {
		if ( !email[0] ) {
			OnlineMenu_Message( "Type the e-mail", qfalse );
			return;
		}
		Q_strncpyz( onlineMenu.email, OnlineMenu_Field( FIELD_EMAIL ), sizeof( onlineMenu.email ) );
	}
	if ( ( onlineMenu.mode == MODE_REGISTER || onlineMenu.mode == MODE_RESET ) &&
		strcmp( OnlineMenu_Field( FIELD_PASSWORD ), OnlineMenu_Field( FIELD_PASSWORD2 ) ) ) {
		OnlineMenu_Message( "The passwords differ", qfalse );
		return;
	}
	Online_JsonEscape( onlineMenu.email, email, sizeof( email ) );
	switch ( onlineMenu.mode ) {
	case MODE_LOGIN:
		OnlineMenu_Send( "/auth/login", va( "{\"email\":\"%s\",\"password\":\"%s\"}", email, password ), OnlineMenu_SessionDone );
		break;
	case MODE_REGISTER:
		OnlineMenu_Send( "/auth/register", va( "{\"email\":\"%s\",\"nick\":\"%s\",\"password\":\"%s\"}", email, nick, password ),
			OnlineMenu_RegisterDone );
		break;
	case MODE_CONFIRM:
		OnlineMenu_Send( "/auth/confirm", va( "{\"email\":\"%s\",\"code\":\"%s\"}", email, code ), OnlineMenu_SessionDone );
		break;
	case MODE_FORGOT:
		OnlineMenu_Send( "/auth/reset_request", va( "{\"email\":\"%s\"}", email ), OnlineMenu_CodeSent );
		break;
	case MODE_RESET:
		OnlineMenu_Send( "/auth/reset", va( "{\"email\":\"%s\",\"code\":\"%s\",\"password\":\"%s\"}", email, code, password ),
			OnlineMenu_SessionDone );
		break;
	case MODE_SESSION:
		UI_PopMenu();
		UI_OnlineLogout();
		break;
	}
}

static void OnlineMenu_Second( void ) {
	char	email[192];

	Online_JsonEscape( onlineMenu.email, email, sizeof( email ) );
	switch ( onlineMenu.mode ) {
	case MODE_LOGIN:
		OnlineMenu_SetMode( MODE_REGISTER );
		break;
	case MODE_CONFIRM:
		OnlineMenu_Send( "/auth/resend", va( "{\"email\":\"%s\"}", email ), OnlineMenu_CodeSent );
		break;
	case MODE_RESET:
		OnlineMenu_Send( "/auth/reset_request", va( "{\"email\":\"%s\"}", email ), OnlineMenu_CodeSent );
		break;
	default:
		OnlineMenu_SetMode( MODE_LOGIN );
		break;
	}
}

static void OnlineMenu_Third( void ) {
	if ( onlineMenu.mode == MODE_LOGIN ) {
		OnlineMenu_SetMode( MODE_FORGOT );
	} else if ( onlineMenu.mode == MODE_CONFIRM || onlineMenu.mode == MODE_RESET ) {
		OnlineMenu_SetMode( MODE_LOGIN );
	}
}

/*
=================
OnlineMenu_Event
=================
*/
static void OnlineMenu_Event( void *ptr, int event ) {
	if ( event != QM_ACTIVATED ) {
		return;
	}
	switch ( ( (menucommon_s *)ptr )->id ) {
	case ID_MAIN:
		OnlineMenu_Main();
		break;
	case ID_SECOND:
		OnlineMenu_Second();
		break;
	case ID_THIRD:
		OnlineMenu_Third();
		break;
	case ID_REMEMBER:
		onlineMenu.remember.checked = !onlineMenu.remember.checked;
		break;
	case ID_SHOWPASSWORD:
		onlineMenu.showPassword.checked = !onlineMenu.showPassword.checked;
		break;
	case ID_BACK:
		UI_PopMenu();
		break;
	}
}

/*
=================
OnlineMenu_ShowButton
=================
*/
static void OnlineMenu_ShowButton( onlineButton_t *button, const char *label, int y ) {
	menucommon_s	*item = &button->item.generic;

	if ( !label ) {
		item->flags |= QMF_HIDDEN | QMF_INACTIVE;
		return;
	}
	Q_strncpyz( button->label, label, sizeof( button->label ) );
	item->flags &= ~( QMF_HIDDEN | QMF_INACTIVE );
	item->y = item->top = y;
	item->bottom = y + button->item.height;
}

/*
=================
OnlineMenu_SetMode

the fields and the buttons of a mode
=================
*/
static void OnlineMenu_SetMode( int mode ) {
	static const int	modeFields[6][FIELD_COUNT + 1] = {
		{ FIELD_SERVER, FIELD_EMAIL, FIELD_PASSWORD, -1 },
		{ FIELD_SERVER, FIELD_EMAIL, FIELD_NICK, FIELD_PASSWORD, FIELD_PASSWORD2, -1 },
		{ FIELD_CODE, -1 },
		{ FIELD_SERVER, FIELD_EMAIL, -1 },
		{ FIELD_CODE, FIELD_PASSWORD, FIELD_PASSWORD2, -1 },
		{ -1 }
	};
	int		index, row, buttonsY, focus = -1;

	onlineMenu.mode = mode;
	onlineMenu.message[0] = 0;
	for ( index = 0; index < FIELD_COUNT; index++ ) {
		onlineMenu.fieldRow[index] = -1;
		onlineMenu.fields[index].generic.flags |= QMF_HIDDEN | QMF_INACTIVE;
	}
	for ( row = 0; modeFields[mode][row] >= 0; row++ ) {
		menufield_s	*field = &onlineMenu.fields[modeFields[mode][row]];
		int			y = ROWS_Y + row * ROW_STEP;

		onlineMenu.fieldRow[modeFields[mode][row]] = row;
		field->generic.flags &= ~( QMF_HIDDEN | QMF_INACTIVE );
		field->generic.y = y + 4;
		field->generic.top = y;
		field->generic.bottom = y + 20;
		if ( focus < 0 && !field->field.buffer[0] ) {
			focus = modeFields[mode][row];
		}
	}
	if ( mode == MODE_CONFIRM || mode == MODE_RESET ) {
		MField_Clear( &onlineMenu.fields[FIELD_CODE].field );
		focus = FIELD_CODE;
	}
	buttonsY = ROWS_Y + row * ROW_STEP + 14;
	if ( mode == MODE_SESSION ) {
		buttonsY = ROWS_Y + 70;
	}

	// the modes with a password: SHOW PASSWORD under the fields
	if ( onlineMenu.fieldRow[FIELD_PASSWORD] >= 0 ) {
		OnlineMenu_ShowButton( &onlineMenu.showPassword, "SHOW PASSWORD", buttonsY - 6 );
		buttonsY += 22;
	} else {
		OnlineMenu_ShowButton( &onlineMenu.showPassword, NULL, 0 );
	}
	OnlineMenu_ShowButton( &onlineMenu.remember, mode == MODE_LOGIN ? "REMEMBER ME ON THIS COMPUTER" : NULL, buttonsY - 6 );
	if ( mode == MODE_LOGIN ) {
		buttonsY += 26;
	} else if ( onlineMenu.fieldRow[FIELD_PASSWORD] >= 0 ) {
		buttonsY += 6;
	}
	switch ( mode ) {
	case MODE_LOGIN:
		OnlineMenu_ShowButton( &onlineMenu.main, "LOG IN", buttonsY );
		OnlineMenu_ShowButton( &onlineMenu.second, "REGISTER", buttonsY + 34 );
		OnlineMenu_ShowButton( &onlineMenu.third, "FORGOT THE PASSWORD", buttonsY + 64 );
		break;
	case MODE_REGISTER:
		OnlineMenu_ShowButton( &onlineMenu.main, "REGISTER", buttonsY );
		OnlineMenu_ShowButton( &onlineMenu.second, "I HAVE AN ACCOUNT", buttonsY + 34 );
		OnlineMenu_ShowButton( &onlineMenu.third, NULL, 0 );
		break;
	case MODE_CONFIRM:
		OnlineMenu_ShowButton( &onlineMenu.main, "CONFIRM", buttonsY );
		OnlineMenu_ShowButton( &onlineMenu.second, "SEND THE CODE AGAIN", buttonsY + 34 );
		OnlineMenu_ShowButton( &onlineMenu.third, "LOG IN", buttonsY + 64 );
		break;
	case MODE_FORGOT:
		OnlineMenu_ShowButton( &onlineMenu.main, "SEND A CODE", buttonsY );
		OnlineMenu_ShowButton( &onlineMenu.second, "LOG IN", buttonsY + 34 );
		OnlineMenu_ShowButton( &onlineMenu.third, NULL, 0 );
		break;
	case MODE_RESET:
		OnlineMenu_ShowButton( &onlineMenu.main, "SET THE PASSWORD", buttonsY );
		OnlineMenu_ShowButton( &onlineMenu.second, "SEND THE CODE AGAIN", buttonsY + 34 );
		OnlineMenu_ShowButton( &onlineMenu.third, "LOG IN", buttonsY + 64 );
		break;
	case MODE_SESSION:
		OnlineMenu_ShowButton( &onlineMenu.main, "LOG OUT", buttonsY );
		OnlineMenu_ShowButton( &onlineMenu.second, NULL, 0 );
		OnlineMenu_ShowButton( &onlineMenu.third, NULL, 0 );
		break;
	}
	if ( focus >= 0 ) {
		Menu_SetCursorToItem( &onlineMenu.menu, &onlineMenu.fields[focus] );
	} else {
		Menu_SetCursorToItem( &onlineMenu.menu, &onlineMenu.main );
	}
}

/*
=================
OnlineMenu_DrawButton
=================
*/
static void OnlineMenu_DrawButton( void *self ) {
	onlineButton_t	*button = (onlineButton_t *)self;
	menucommon_s	*item = &button->item.generic;
	// the keyboard focus, or the mouse over it (a field keeps the focus then: UI_MouseEvent)
	qboolean		focus = ( item->parent->cursor == item->menuPosition ) || ( item->flags & QMF_HASMOUSEFOCUS );
	int				textY = item->y + ( button->item.height - TINYFONT_HEIGHT ) / 2;
	float			*color = focus ? colorWhite : ( button->strong ? onlineAccentColor : onlineTextColor );

	if ( button->checkBox ) {
		UI_FillRect( item->x, item->y + 3, 14, 14, focus ? onlineFocusColor : onlineButtonColor );
		UI_DrawRect( item->x, item->y + 3, 14, 14, focus ? onlineAccentColor : onlineBorderColor );
		if ( button->checked ) {
			UI_FillRect( item->x + 4, item->y + 7, 6, 6, onlineAccentColor );
		}
		UI_DrawString( item->x + 22, textY, button->label, UI_LEFT | UI_TINYFONT, color );
		return;
	}
	UI_FillRect( item->x, item->y, button->item.width, button->item.height,
		focus ? onlineFocusColor : ( button->strong ? onlineMarkedColor : onlineButtonColor ) );
	UI_DrawRect( item->x, item->y, button->item.width, button->item.height,
		( focus || button->strong ) ? onlineAccentColor : onlineBorderColor );
	UI_DrawString( item->x + button->item.width / 2, textY, button->label, UI_CENTER | UI_TINYFONT, color );
}

/*
=================
OnlineMenu_DrawCursor

04.12.2026: the blinking text cursor of the field with the focus (MField_Draw draws it
only with UI_PULSE, which also makes the text pulse)
=================
*/
static void OnlineMenu_DrawCursor( menufield_s *field ) {
	int		prestep = 0;

	if ( (int)strlen( field->field.buffer ) + 1 > field->field.widthInChars ) {
		prestep = field->field.scroll;		// as MField_Draw has just set it
	}
	if ( ( uis.realtime / 500 ) & 1 ) {
		return;		// blinking: half a second on, half off
	}
	// a vertical bar before the character (Insert: a frame over it)
	if ( trap_Key_GetOverstrikeMode() ) {
		UI_DrawRect( field->generic.x + ( field->field.cursor - prestep ) * SMALLCHAR_WIDTH, field->generic.y - 1,
			SMALLCHAR_WIDTH, SMALLCHAR_HEIGHT + 2, onlineAccentColor );
	} else {
		UI_FillRect( field->generic.x + ( field->field.cursor - prestep ) * SMALLCHAR_WIDTH - 1, field->generic.y - 1,
			2, SMALLCHAR_HEIGHT + 2, onlineAccentColor );
	}
}

/*
=================
OnlineMenu_DrawField

a field in a box; passwords as '*'; the cursor in the field with the focus
=================
*/
static void OnlineMenu_DrawField( void *self ) {
	menufield_s		*field = (menufield_s *)self;
	qboolean		focus = ( field->generic.parent->cursor == field->generic.menuPosition );
	int				id = field->generic.id - ID_FIELD0;
	char			saved[MAX_EDIT_LINE];
	int				index, length;

	UI_FillRect( field->generic.left, field->generic.top, field->generic.right - field->generic.left,
		field->generic.bottom - field->generic.top, onlineButtonColor );
	UI_DrawRect( field->generic.left, field->generic.top, field->generic.right - field->generic.left,
		field->generic.bottom - field->generic.top, focus ? onlineAccentColor : onlineBorderColor );
	UI_DrawString( OPANEL_X + OPANEL_PAD, field->generic.top + 6, onlineFieldLabels[id], UI_LEFT | UI_TINYFONT,
		focus ? onlineAccentColor : onlineDimColor );
	if ( ( id != FIELD_PASSWORD && id != FIELD_PASSWORD2 ) || onlineMenu.showPassword.checked ) {
		MField_Draw( &field->field, field->generic.x, field->generic.y, UI_SMALLFONT, focus ? colorWhite : onlineTextColor );
		if ( focus ) {
			OnlineMenu_DrawCursor( field );
		}
		return;
	}
	Q_strncpyz( saved, field->field.buffer, sizeof( saved ) );
	length = strlen( field->field.buffer );
	for ( index = 0; index < length; index++ ) {
		field->field.buffer[index] = '*';
	}
	MField_Draw( &field->field, field->generic.x, field->generic.y, UI_SMALLFONT, focus ? colorWhite : onlineTextColor );
	Q_strncpyz( field->field.buffer, saved, sizeof( field->field.buffer ) );
	if ( focus ) {
		OnlineMenu_DrawCursor( field );
	}
}

/*
=================
OnlineMenu_Draw
=================
*/
static void OnlineMenu_Draw( void ) {
	static const char	*titles[6] = { "LOG IN", "REGISTER", "THE CODE FROM THE LETTER", "A NEW PASSWORD",
		"A NEW PASSWORD", "ACCOUNT SERVER" };
	int		y;

	UI_DrawNamedPic( 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, "menu/art/hangar" );
	UI_FillRect( 0, 0, SCREEN_WIDTH, 22, onlineBarColor );
	UI_FillRect( 0, 22, SCREEN_WIDTH, 1, onlineRuleColor );
	UI_DrawString( 10, 5, "ACCOUNT SERVER", UI_LEFT | UI_TINYFONT, onlineAccentColor );
	UI_DrawString( 630, 5, UI_Cvar_VariableString( "ui_accountServer" ), UI_RIGHT | UI_TINYFONT, onlineDimColor );

	UI_FillRect( OPANEL_X, OPANEL_Y, OPANEL_W, OPANEL_H, onlinePanelColor );
	UI_FillRect( OPANEL_X, OPANEL_Y, OPANEL_W, 2, onlineAccentColor );
	UI_DrawString( OPANEL_X + OPANEL_PAD, OPANEL_Y + 10, titles[onlineMenu.mode], UI_LEFT | UI_TINYFONT, onlineAccentColor );
	y = OPANEL_Y + 30;
	switch ( onlineMenu.mode ) {
	case MODE_LOGIN:
		UI_DrawString( OPANEL_X + OPANEL_PAD, y, "The e-mail and the password of the registration", UI_LEFT | UI_TINYFONT, onlineDimColor );
		break;
	case MODE_REGISTER:
		UI_DrawString( OPANEL_X + OPANEL_PAD, y, "Nick: 3-16 latin letters and digits; password: 8 or more", UI_LEFT | UI_TINYFONT, onlineDimColor );
		break;
	case MODE_CONFIRM:
	case MODE_RESET:
		UI_DrawString( OPANEL_X + OPANEL_PAD, y, va( "The 6 digits from the letter to %s", onlineMenu.email ), UI_LEFT | UI_TINYFONT, onlineDimColor );
		break;
	case MODE_FORGOT:
		UI_DrawString( OPANEL_X + OPANEL_PAD, y, "A code for a new password goes to the e-mail", UI_LEFT | UI_TINYFONT, onlineDimColor );
		break;
	case MODE_SESSION:
		UI_DrawString( OPANEL_X + OPANEL_PAD, ROWS_Y, va( "Flying as %s", uiAccount.nick ), UI_LEFT | UI_SMALLFONT, onlineTextColor );
		UI_DrawString( OPANEL_X + OPANEL_PAD, ROWS_Y + 24, UI_Cvar_VariableString( "ui_onlineEmail" ), UI_LEFT | UI_TINYFONT, onlineDimColor );
		UI_DrawString( OPANEL_X + OPANEL_PAD, ROWS_Y + 40, "The hangar is kept on the account server", UI_LEFT | UI_TINYFONT, onlineDimColor );
		break;
	}
	UI_FillRect( OPANEL_X + OPANEL_PAD, OPANEL_Y + OPANEL_H - 40, OPANEL_W - 2 * OPANEL_PAD, 1, onlineRuleColor );
	UI_DrawString( OPANEL_X + OPANEL_PAD, OPANEL_Y + OPANEL_H - 32, "Local pilots stay: PILOTS - choose one",
		UI_LEFT | UI_TINYFONT, onlineDimColor );
	UI_DrawString( OPANEL_X + OPANEL_PAD, OPANEL_Y + OPANEL_H - 18, "Their progress does not move to the server",
		UI_LEFT | UI_TINYFONT, onlineDimColor );

	Menu_Draw( &onlineMenu.menu );
	if ( onlineMenu.message[0] ) {
		UI_DrawString( OPANEL_X + OPANEL_W / 2, OPANEL_Y + OPANEL_H + 8, onlineMenu.message, UI_CENTER | UI_TINYFONT,
			onlineMenu.messageGood ? onlineGoodColor : color_red );
	}
}

/*
=================
OnlineMenu_Key

Enter in a field: the next field, after the last one - the main action
=================
*/
static sfxHandle_t OnlineMenu_Key( int key ) {
	int		index;

	if ( key == K_ENTER || key == K_KP_ENTER || key == K_TAB ) {
		for ( index = 0; index < FIELD_COUNT; index++ ) {
			if ( onlineMenu.fieldRow[index] >= 0 && onlineMenu.menu.cursor == onlineMenu.fields[index].generic.menuPosition ) {
				int		next, best = -1;
				for ( next = 0; next < FIELD_COUNT; next++ ) {
					if ( onlineMenu.fieldRow[next] == onlineMenu.fieldRow[index] + 1 ) {
						best = next;
					}
				}
				if ( best >= 0 ) {
					Menu_SetCursorToItem( &onlineMenu.menu, &onlineMenu.fields[best] );
				} else if ( key != K_TAB ) {
					OnlineMenu_Main();
				}
				return 0;
			}
		}
	}
	return Menu_DefaultKey( &onlineMenu.menu, key );
}

/*
=================
OnlineMenu_InitButton
=================
*/
static void OnlineMenu_InitButton( onlineButton_t *button, int id, int x, int y, int width, int height ) {
	menubitmap_s	*item = &button->item;

	item->generic.type		= MTYPE_BITMAP;
	item->generic.flags		= QMF_NODEFAULTINIT;
	item->generic.id		= id;
	item->generic.callback	= OnlineMenu_Event;
	item->generic.ownerdraw	= OnlineMenu_DrawButton;
	item->generic.x			= x;
	item->generic.y			= y;
	item->width				= width;
	item->height			= height;
	item->generic.left		= x;
	item->generic.top		= y;
	item->generic.right		= x + width;
	item->generic.bottom	= y + height;
	Menu_AddItem( &onlineMenu.menu, item );
}

/*
=================
UI_OnlineMenu

the window of the account server: logged in - who and LOG OUT; otherwise the login
=================
*/
void UI_OnlineMenu( void ) {
	int		index;

	memset( &onlineMenu, 0, sizeof( onlineMenu ) );
	onlineMenu.menu.fullscreen = qtrue;
	onlineMenu.menu.wrapAround = qtrue;
	onlineMenu.menu.draw = OnlineMenu_Draw;
	onlineMenu.menu.key = OnlineMenu_Key;

	for ( index = 0; index < FIELD_COUNT; index++ ) {
		menufield_s	*field = &onlineMenu.fields[index];

		field->generic.type			= MTYPE_FIELD;
		field->generic.flags		= QMF_NODEFAULTINIT | QMF_SMALLFONT | QMF_HIDDEN | QMF_INACTIVE;
		field->generic.id			= ID_FIELD0 + index;
		field->generic.ownerdraw	= OnlineMenu_DrawField;
		field->generic.x			= FIELD_X + 4;
		field->generic.left			= FIELD_X;
		field->generic.right		= FIELD_X + FIELD_W;
		field->field.widthInChars	= ( FIELD_W - 12 ) / SMALLCHAR_WIDTH;
		field->field.maxchars		= index == FIELD_CODE ? 6 : ( index == FIELD_NICK ? 16 : 72 );
		if ( index == FIELD_CODE ) {
			field->generic.flags |= QMF_NUMBERSONLY;
		}
		Menu_AddItem( &onlineMenu.menu, field );
	}
	Q_strncpyz( onlineMenu.fields[FIELD_SERVER].field.buffer, UI_Cvar_VariableString( "ui_accountServer" ),
		sizeof( onlineMenu.fields[FIELD_SERVER].field.buffer ) );
	Q_strncpyz( onlineMenu.fields[FIELD_EMAIL].field.buffer, UI_Cvar_VariableString( "ui_onlineEmail" ),
		sizeof( onlineMenu.fields[FIELD_EMAIL].field.buffer ) );

	OnlineMenu_InitButton( &onlineMenu.showPassword, ID_SHOWPASSWORD, FIELD_X, 0, FIELD_W, 20 );
	onlineMenu.showPassword.checkBox = qtrue;
	OnlineMenu_InitButton( &onlineMenu.remember, ID_REMEMBER, FIELD_X, 0, FIELD_W, 20 );
	onlineMenu.remember.checkBox = qtrue;
	onlineMenu.remember.checked = qtrue;
	OnlineMenu_InitButton( &onlineMenu.main, ID_MAIN, FIELD_X, 0, FIELD_W, 26 );
	onlineMenu.main.strong = qtrue;
	OnlineMenu_InitButton( &onlineMenu.second, ID_SECOND, FIELD_X, 0, FIELD_W, 22 );
	OnlineMenu_InitButton( &onlineMenu.third, ID_THIRD, FIELD_X, 0, FIELD_W, 22 );
	OnlineMenu_InitButton( &onlineMenu.back, ID_BACK, 10, 442, 96, 24 );
	Q_strncpyz( onlineMenu.back.label, "BACK", sizeof( onlineMenu.back.label ) );

	UI_PushMenu( &onlineMenu.menu );
	OnlineMenu_SetMode( uiAccount.online ? MODE_SESSION : MODE_LOGIN );
}
