/*
===========================================================================
WALKER (04.12.2026): the results of the battle, as in War Robots.

When the battle is over the server sends the results of all the players
("wstats", g_robots.c G_RobotRewards); the cgame puts them into the cvars
walker_battle ("<winner> <my client> <gametype> <count>") and walker_battle0..
("<client> <team> <score> <damage> <assists> <kills> <beacons> <points>
<credits> <experience>") and opens this menu (console command "battleresult").

- the title: VICTORY! / DEFEAT / DRAW and the place in the team (by the score of
  the battle: the damage first, then the kills, beacons and assists);
- REWARDS: what the player did (damage, assists, destroyed, beacons, score) and
  what he got (credits, development points, experience);
- TEAM: the allies and the enemies with the same columns ("free for all": all
  the players in one table);
- TO HANGAR leaves the battle, NEXT BATTLE tells the server the player is ready
  (client command "ready") - the next battle starts when all are ready or ten
  seconds after the first one.

TAB changes the page, ENTER is NEXT BATTLE, ESC opens the game menu (the
results come back a second after it is closed). The menu closes itself when a
new map starts (the cgame clears walker_battle).

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "ui_local.h"

#define PAGE_REWARDS		0
#define PAGE_TEAM			1

#define TAB_Y				64
#define TAB_W				118
#define TAB_H				18
#define TAB_REWARDS_X		( SCREEN_WIDTH / 2 - TAB_W - 2 )
#define TAB_TEAM_X			( SCREEN_WIDTH / 2 + 2 )
#define BUTTON_Y			440
#define BUTTON_H			22
#define HANGAR_X			20
#define HANGAR_W			120
#define NEXT_W				150
#define NEXT_X				( SCREEN_WIDTH - 20 - NEXT_W )
#define TABLE_Y				96
#define ROW_H				16

typedef struct {
	int		client;
	int		team;
	int		score;
	int		damage;
	int		assists;
	int		kills;
	int		beacons;
	int		points;
	int		credits;
	int		experience;
	char	name[32];
} battleLine_t;

typedef struct {
	menuframework_s	menu;
	int				page;
	qboolean		ready;
	int				winner;
	int				myClient;
	int				gametype;
	int				count;
	battleLine_t	lines[MAX_CLIENTS];
	battleLine_t	*me;
	int				place;			// in the team ("free for all": of all)
} battleResultInfo_t;

static battleResultInfo_t	resultInfo;

static vec4_t resultShadeColor = { 0.02f, 0.08f, 0.12f, 0.92f };
static vec4_t resultPanelColor = { 0.06f, 0.16f, 0.22f, 0.95f };
static vec4_t resultTileColor = { 0.09f, 0.21f, 0.29f, 1.00f };
static vec4_t resultTabColor = { 0.10f, 0.25f, 0.35f, 1.00f };
static vec4_t resultTabActiveColor = { 0.62f, 0.95f, 0.96f, 1.00f };
static vec4_t resultDarkTextColor = { 0.04f, 0.12f, 0.18f, 1.00f };
static vec4_t resultTextColor = { 0.90f, 0.93f, 0.95f, 1.00f };
static vec4_t resultDimColor = { 0.55f, 0.66f, 0.72f, 1.00f };
static vec4_t resultVictoryColor = { 0.35f, 1.00f, 0.75f, 1.00f };
static vec4_t resultDefeatColor = { 1.00f, 0.35f, 0.30f, 1.00f };
static vec4_t resultAllyColor = { 0.10f, 0.45f, 0.80f, 1.00f };
static vec4_t resultEnemyColor = { 0.75f, 0.25f, 0.22f, 1.00f };
static vec4_t resultMineColor = { 0.20f, 0.40f, 0.55f, 1.00f };
static vec4_t resultMoneyColor = { 1.00f, 0.85f, 0.35f, 1.00f };
static vec4_t resultPointsColor = { 0.45f, 0.95f, 0.45f, 1.00f };
static vec4_t resultNextColor = { 1.00f, 0.50f, 0.15f, 1.00f };
static vec4_t resultNextFocusColor = { 1.00f, 0.62f, 0.30f, 1.00f };

static void Result_Text( int x, int y, const char *text, int style, float *color ) {
	UI_DrawString( x, y, text, style | UI_THINFONT, color );
}

static void Result_Tiny( int x, int y, const char *text, int style, float *color ) {
	UI_DrawString( x, y, text, style | UI_TINYFONT, color );
}

// 1234567 -> "1 234 567"
static const char *Result_Number( int value ) {
	static char	text[4][24];
	static int	which;
	char		digits[16];
	char		*out;
	int			length, index;

	which = ( which + 1 ) & 3;
	out = text[which];
	if ( value < 0 ) {
		*out++ = '-';
		value = -value;
	}
	Com_sprintf( digits, sizeof( digits ), "%i", value );
	length = strlen( digits );
	for ( index = 0; index < length; index++ ) {
		*out++ = digits[index];
		if ( ( length - index - 1 ) % 3 == 0 && index < length - 1 ) {
			*out++ = ' ';
		}
	}
	*out = 0;
	return text[which];
}

// numbers separated by spaces; how many were read (the sscanf of the VM reads, but always
// returns 0)
static int Result_Ints( const char *text, int *values, int count ) {
	int		read = 0;

	while ( read < count ) {
		qboolean	negative = qfalse;
		int			value = 0;

		while ( *text == ' ' ) {
			text++;
		}
		if ( *text == '-' ) {
			negative = qtrue;
			text++;
		}
		if ( *text < '0' || *text > '9' ) {
			break;
		}
		while ( *text >= '0' && *text <= '9' ) {
			value = value * 10 + *text - '0';
			text++;
		}
		values[read++] = negative ? -value : value;
	}
	return read;
}

static qboolean Result_TeamGame( void ) {
	return resultInfo.gametype >= GT_TEAM;
}

/*
=================
Result_Read

the results from the cvars; qfalse - none (a new map)
=================
*/
static qboolean Result_Read( void ) {
	char	text[MAX_CVAR_VALUE_STRING];
	int		index, better, header[4], values[10];

	trap_Cvar_VariableStringBuffer( "walker_battle", text, sizeof( text ) );
	if ( !text[0] ) {
		return qfalse;
	}
	if ( Result_Ints( text, header, 4 ) != 4 ) {
		return qfalse;
	}
	resultInfo.winner = header[0];
	resultInfo.myClient = header[1];
	resultInfo.gametype = header[2];
	resultInfo.count = header[3];
	if ( resultInfo.count > MAX_CLIENTS ) {
		resultInfo.count = MAX_CLIENTS;
	}
	resultInfo.me = NULL;
	for ( index = 0; index < resultInfo.count; index++ ) {
		battleLine_t	*line = &resultInfo.lines[index];
		char			info[MAX_INFO_STRING];

		trap_Cvar_VariableStringBuffer( va( "walker_battle%i", index ), text, sizeof( text ) );
		memset( line, 0, sizeof( *line ) );
		if ( Result_Ints( text, values, 10 ) != 10 ) {
			continue;
		}
		line->client = values[0];
		line->team = values[1];
		line->score = values[2];
		line->damage = values[3];
		line->assists = values[4];
		line->kills = values[5];
		line->beacons = values[6];
		line->points = values[7];
		line->credits = values[8];
		line->experience = values[9];
		trap_GetConfigString( CS_PLAYERS + line->client, info, sizeof( info ) );
		Q_strncpyz( line->name, Info_ValueForKey( info, "n" ), sizeof( line->name ) );
		Q_CleanStr( line->name );
		if ( line->client == resultInfo.myClient ) {
			resultInfo.me = line;
		}
	}
	// the place: how many of the team (of all) have a better score
	resultInfo.place = 1;
	if ( resultInfo.me ) {
		for ( index = 0; index < resultInfo.count; index++ ) {
			battleLine_t	*line = &resultInfo.lines[index];

			if ( line == resultInfo.me || ( Result_TeamGame() && line->team != resultInfo.me->team ) ) {
				continue;
			}
			better = line->score > resultInfo.me->score
				|| ( line->score == resultInfo.me->score && line->damage > resultInfo.me->damage );
			if ( better ) {
				resultInfo.place++;
			}
		}
	}
	return qtrue;
}

/*
=================
Result_Tile

one number of the battle: the value big, the label under it
=================
*/
static void Result_Tile( int x, int width, const char *value, const char *label, float *color ) {
	UI_FillRect( x, TABLE_Y, width, 44, resultTileColor );
	UI_DrawString( x + width / 2, TABLE_Y + 6, value, UI_CENTER | UI_SMALLFONT, color );
	Result_Tiny( x + width / 2, TABLE_Y + 27, label, UI_CENTER, resultDimColor );
}

static void Result_RewardRow( int y, const char *label, int value, float *color ) {
	Result_Tiny( 150, y + 3, label, UI_LEFT, resultTextColor );
	UI_DrawString( 490, y, va( "+%s", Result_Number( value ) ), UI_RIGHT | UI_SMALLFONT, color );
}

/*
=================
Result_DrawRewards
=================
*/
static void Result_DrawRewards( void ) {
	battleLine_t	*me = resultInfo.me;
	int				tiles = resultInfo.gametype == GT_BEACONS ? 5 : 4, width, x, gap = 6;

	if ( !me ) {
		Result_Text( SCREEN_WIDTH / 2, TABLE_Y + 20, "you watched this battle", UI_CENTER, resultDimColor );
		return;
	}
	width = ( SCREEN_WIDTH - 40 - ( tiles - 1 ) * gap ) / tiles;
	x = 20;
	Result_Tile( x, width, Result_Number( me->damage ), "DAMAGE DONE", resultTextColor );
	x += width + gap;
	Result_Tile( x, width, va( "%i", me->assists ), "ASSISTS", resultTextColor );
	x += width + gap;
	Result_Tile( x, width, va( "%i", me->kills ), "DESTROYED", resultTextColor );
	x += width + gap;
	if ( resultInfo.gametype == GT_BEACONS ) {
		Result_Tile( x, width, va( "%i", me->beacons ), "BEACONS CAPTURED", resultTextColor );
		x += width + gap;
	}
	Result_Tile( x, width, Result_Number( me->score ), "SCORE", resultVictoryColor );

	UI_FillRect( 130, 160, 380, 120, resultPanelColor );
	Result_Tiny( 140, 166, "REWARDS", UI_LEFT, resultDimColor );
	Result_RewardRow( 190, "CREDITS", me->credits, resultMoneyColor );
	Result_RewardRow( 218, "DEVELOPMENT POINTS", me->points, resultPointsColor );
	Result_RewardRow( 246, "PILOT EXPERIENCE", me->experience, resultTextColor );
	Result_Text( SCREEN_WIDTH / 2, 292, "the score of the battle: damage / 1000 + 60 a robot destroyed + 50 a beacon + 30 an assist",
		UI_CENTER, resultDimColor );
}

/*
=================
Result_DrawTable

the players of one team (team < 0: all) by their score
=================
*/
static void Result_DrawTable( int x, int width, int team, const char *title, float *color ) {
	int		order[MAX_CLIENTS], count = 0, index, other, y;
	qboolean beacons = resultInfo.gametype == GT_BEACONS;
	int		columnScore = x + width - 175, columnDamage = x + width - 120, columnAssists = x + width - 92;
	int		columnKills = x + width - 66, columnBeacons = x + width - 40, columnCredits = x + width - 6;

	for ( index = 0; index < resultInfo.count; index++ ) {
		if ( team < 0 || resultInfo.lines[index].team == team ) {
			order[count++] = index;
		}
	}
	// by the score, the best first
	for ( index = 0; index < count; index++ ) {
		for ( other = index + 1; other < count; other++ ) {
			battleLine_t	*one = &resultInfo.lines[order[index]], *two = &resultInfo.lines[order[other]];

			if ( two->score > one->score || ( two->score == one->score && two->damage > one->damage ) ) {
				int		swap = order[index];
				order[index] = order[other];
				order[other] = swap;
			}
		}
	}
	UI_FillRect( x, TABLE_Y, width, 20, color );
	Result_Tiny( x + 6, TABLE_Y + 4, title, UI_LEFT, colorWhite );
	Result_Text( columnScore, TABLE_Y + 6, "SCORE", UI_RIGHT, colorWhite );
	Result_Text( columnDamage, TABLE_Y + 6, "DAMAGE", UI_RIGHT, colorWhite );
	Result_Text( columnAssists, TABLE_Y + 6, "AST", UI_RIGHT, colorWhite );
	Result_Text( columnKills, TABLE_Y + 6, "KILL", UI_RIGHT, colorWhite );
	if ( beacons ) {
		Result_Text( columnBeacons, TABLE_Y + 6, "BCN", UI_RIGHT, colorWhite );
	}
	Result_Text( columnCredits, TABLE_Y + 6, "CR", UI_RIGHT, colorWhite );
	y = TABLE_Y + 22;
	for ( index = 0; index < count; index++, y += ROW_H + 2 ) {
		battleLine_t	*line = &resultInfo.lines[order[index]];
		char			name[16];

		UI_FillRect( x, y, width, ROW_H, line == resultInfo.me ? resultMineColor : resultPanelColor );
		Q_strncpyz( name, line->name, sizeof( name ) );
		Result_Text( x + 6, y + 3, name, UI_LEFT, resultTextColor );
		Result_Text( columnScore, y + 3, Result_Number( line->score ), UI_RIGHT, resultTextColor );
		Result_Text( columnDamage, y + 3, Result_Number( line->damage ), UI_RIGHT, resultTextColor );
		Result_Text( columnAssists, y + 3, va( "%i", line->assists ), UI_RIGHT, resultTextColor );
		Result_Text( columnKills, y + 3, va( "%i", line->kills ), UI_RIGHT, resultTextColor );
		if ( beacons ) {
			Result_Text( columnBeacons, y + 3, va( "%i", line->beacons ), UI_RIGHT, resultTextColor );
		}
		Result_Text( columnCredits, y + 3, Result_Number( line->credits ), UI_RIGHT, resultMoneyColor );
	}
}

/*
=================
Result_DrawTeam
=================
*/
static void Result_DrawTeam( void ) {
	int		myTeam;

	if ( !Result_TeamGame() ) {
		Result_DrawTable( 20, SCREEN_WIDTH - 40, -1, "PLAYERS", resultAllyColor );
		return;
	}
	myTeam = resultInfo.me ? resultInfo.me->team : TEAM_BLUE;
	Result_DrawTable( 8, 308, myTeam, "ALLIES", resultAllyColor );
	Result_DrawTable( 324, 308, myTeam == TEAM_RED ? TEAM_BLUE : TEAM_RED, "ENEMIES", resultEnemyColor );
}

static void Result_Button( int x, int width, const char *label, float *fill, float *text ) {
	UI_FillRect( x, BUTTON_Y, width, BUTTON_H, fill );
	UI_DrawRect( x, BUTTON_Y, width, BUTTON_H, UI_CursorInRect( x, BUTTON_Y, width, BUTTON_H ) ? colorWhite : resultDimColor );
	Result_Tiny( x + width / 2, BUTTON_Y + ( BUTTON_H - TINYFONT_HEIGHT ) / 2, label, UI_CENTER, text );
}

/*
=================
Result_Draw
=================
*/
static void Result_Draw( void ) {
	const char	*title;
	float		*titleColor;

	if ( !Result_Read() ) {
		UI_PopMenu();
		return;
	}
	UI_FillRect( 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, resultShadeColor );

	// the title and the place
	if ( Result_TeamGame() ) {
		if ( resultInfo.winner != TEAM_RED && resultInfo.winner != TEAM_BLUE ) {
			title = "DRAW";
			titleColor = resultTextColor;
		} else if ( resultInfo.me && resultInfo.me->team == resultInfo.winner ) {
			title = "VICTORY!";
			titleColor = resultVictoryColor;
		} else {
			title = "DEFEAT";
			titleColor = resultDefeatColor;
		}
	} else {
		title = resultInfo.place == 1 ? "VICTORY!" : "BATTLE OVER";
		titleColor = resultInfo.place == 1 ? resultVictoryColor : resultTextColor;
	}
	UI_DrawString( SCREEN_WIDTH / 2, 18, title, UI_CENTER | UI_BIGFONT, titleColor );
	if ( resultInfo.me ) {
		UI_DrawString( SCREEN_WIDTH / 2, 42, va( Result_TeamGame() ? "PLACE IN THE TEAM: %i" : "PLACE: %i", resultInfo.place ),
			UI_CENTER | UI_SMALLFONT, resultTextColor );
	}

	// the tabs
	UI_FillRect( TAB_REWARDS_X, TAB_Y, TAB_W, TAB_H, resultInfo.page == PAGE_REWARDS ? resultTabActiveColor : resultTabColor );
	UI_FillRect( TAB_TEAM_X, TAB_Y, TAB_W, TAB_H, resultInfo.page == PAGE_TEAM ? resultTabActiveColor : resultTabColor );
	Result_Tiny( TAB_REWARDS_X + TAB_W / 2, TAB_Y + 3, "REWARDS", UI_CENTER,
		resultInfo.page == PAGE_REWARDS ? resultDarkTextColor : resultTextColor );
	Result_Tiny( TAB_TEAM_X + TAB_W / 2, TAB_Y + 3, Result_TeamGame() ? "TEAM" : "PLAYERS", UI_CENTER,
		resultInfo.page == PAGE_TEAM ? resultDarkTextColor : resultTextColor );
	UI_FillRect( 0, TAB_Y + TAB_H + 1, SCREEN_WIDTH, 1, resultTabColor );

	if ( resultInfo.page == PAGE_REWARDS ) {
		Result_DrawRewards();
	} else {
		Result_DrawTeam();
	}

	// the buttons
	Result_Button( HANGAR_X, HANGAR_W, "< TO HANGAR", resultPanelColor, resultTextColor );
	if ( resultInfo.ready ) {
		Result_Button( NEXT_X, NEXT_W, "WAITING FOR OTHERS", resultTabColor, resultDimColor );
	} else {
		Result_Button( NEXT_X, NEXT_W, "NEXT BATTLE", UI_CursorInRect( NEXT_X, BUTTON_Y, NEXT_W, BUTTON_H )
			? resultNextFocusColor : resultNextColor, colorWhite );
	}
	Result_Text( SCREEN_WIDTH / 2, BUTTON_Y + 6, "TAB: the other page    ENTER: next battle    ESC: menu", UI_CENTER, resultDimColor );
}

static void Result_Next( void ) {
	if ( !resultInfo.ready ) {
		resultInfo.ready = qtrue;
		trap_Cmd_ExecuteText( EXEC_APPEND, "cmd ready\n" );
	}
}

/*
=================
Result_Key
=================
*/
static sfxHandle_t Result_Key( int key ) {
	switch ( key ) {
	case K_MOUSE1:
		if ( UI_CursorInRect( TAB_REWARDS_X, TAB_Y, TAB_W, TAB_H ) ) {
			resultInfo.page = PAGE_REWARDS;
		} else if ( UI_CursorInRect( TAB_TEAM_X, TAB_Y, TAB_W, TAB_H ) ) {
			resultInfo.page = PAGE_TEAM;
		} else if ( UI_CursorInRect( HANGAR_X, BUTTON_Y, HANGAR_W, BUTTON_H ) ) {
			trap_Cmd_ExecuteText( EXEC_APPEND, "disconnect\n" );
		} else if ( UI_CursorInRect( NEXT_X, BUTTON_Y, NEXT_W, BUTTON_H ) ) {
			Result_Next();
		}
		return 0;
	case K_TAB:
		resultInfo.page = !resultInfo.page;
		return 0;
	case K_ENTER:
	case K_KP_ENTER:
		Result_Next();
		return 0;
	case K_ESCAPE:
		UI_InGameMenu();
		return 0;
	}
	return 0;
}

/*
=================
UI_BattleResultMenu
=================
*/
void UI_BattleResultMenu( void ) {
	static char	lastBattle[MAX_CVAR_VALUE_STRING];
	char		battle[MAX_CVAR_VALUE_STRING];

	if ( uis.activemenu == &resultInfo.menu ) {
		return;
	}
	if ( !Result_Read() ) {
		return;
	}
	// a new battle: from the rewards, not ready yet
	trap_Cvar_VariableStringBuffer( "walker_battle0", battle, sizeof( battle ) );
	if ( strcmp( battle, lastBattle ) ) {
		Q_strncpyz( lastBattle, battle, sizeof( lastBattle ) );
		resultInfo.page = PAGE_REWARDS;
		resultInfo.ready = qfalse;
	}
	resultInfo.menu.fullscreen = qfalse;
	resultInfo.menu.wrapAround = qtrue;
	resultInfo.menu.draw = Result_Draw;
	resultInfo.menu.key = Result_Key;
	resultInfo.menu.nitems = 0;
	UI_PushMenu( &resultInfo.menu );
	trap_Key_SetCatcher( KEYCATCH_UI );
}
