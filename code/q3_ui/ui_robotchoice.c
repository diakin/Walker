/*
===========================================================================
WALKER (29.11.2026): the choice of the robot before a drop, as in War Robots.

At the start of a battle and after the loss of a robot the player sees the cards
of the robots he brought (userinfo walker_robots, BG_RobotParseList): the robot
turning on its card, name and level, weapons, structure. A click on a card or
keys 1-5 drop him on that robot ("robot <index>" to the server, g_robots.c);
ENTER takes the marked one (the one the server drops on without a choice).
Lost robots (beacon capture) are grey and cannot be chosen. ESC opens the game
menu over the cards.

02.12.2026: the same cards change the robot in the battle (key R, ROBOT_CHOICE_SWITCH):
the robot of the battle is marked "IN BATTLE", a click on another one brings it in at
a spawn point of the team; R, ESC or a click on the robot of the battle close the cards
and nothing changes.

The cgame opens this menu (console command "robotchoice", cg_draw.c) and keeps
the cvar cg_robotChoice up to date: "<stats[STAT_ROBOT_CHOICE]> <team>"
(bg_robots.h ROBOT_CHOICE_*); when the choice is over (ROBOT_CHOICE_OPEN
cleared) the menu closes itself.

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "ui_local.h"

#define CARD_W			112
#define CARD_H			196
#define CARD_GAP		8
#define CARD_Y			118
#define PREVIEW_TOP		20			// from the top of the card
#define PREVIEW_H		116
#define TURN_SPEED		20.0f		// degrees per second

typedef struct {
	menuframework_s	menu;
	battleRobot_t	robots[ROBOT_HANGAR_SIZE];
	int				numRobots;
	playerInfo_t	players[ROBOT_HANGAR_SIZE];
	char			loadedModel[ROBOT_HANGAR_SIZE][MAX_QPATH];
	qhandle_t		weaponModels[RWEAPON_COUNT];
	float			yaw;
	int				lastTime;
	int				state;			// stats[STAT_ROBOT_CHOICE]
	int				team;
	char			list[MAX_CVAR_VALUE_STRING];
} robotChoiceInfo_t;

static robotChoiceInfo_t	choiceInfo;

static vec4_t choiceShadeColor = { 0.0f, 0.0f, 0.0f, 0.50f };
static vec4_t choiceCardColor = { 0.06f, 0.11f, 0.16f, 0.82f };
static vec4_t choiceLostColor = { 0.05f, 0.05f, 0.05f, 0.70f };
static vec4_t choiceDimColor = { 0.55f, 0.62f, 0.66f, 1.00f };
static vec4_t choiceTextColor = { 0.88f, 0.90f, 0.92f, 1.00f };
static vec4_t choiceAccentColor = { 1.00f, 0.55f, 0.15f, 1.00f };
static vec4_t choiceEdgeColor = { 0.55f, 0.62f, 0.66f, 0.45f };
static vec4_t choiceRedColor = { 0.95f, 0.25f, 0.20f, 1.00f };


/*
=================
RobotChoice_ReadState

the cvar of the cgame; qfalse - the choice is over
=================
*/
static qboolean RobotChoice_ReadState( void ) {
	char	buffer[64];
	char	*team;

	trap_Cvar_VariableStringBuffer( "cg_robotChoice", buffer, sizeof( buffer ) );
	choiceInfo.state = atoi( buffer ) & 0xffff;
	team = strchr( buffer, ' ' );
	choiceInfo.team = team ? atoi( team + 1 ) : TEAM_FREE;
	return ( choiceInfo.state & ROBOT_CHOICE_OPEN ) != 0;
}


/*
=================
RobotChoice_Lost
=================
*/
static qboolean RobotChoice_Lost( int index ) {
	return ( choiceInfo.state & ( 1 << index ) & ROBOT_CHOICE_LOST_MASK ) != 0;
}


/*
=================
RobotChoice_SyncRobots

the robots of the userinfo, their models in the paint chosen in the hangar (01.12.2026:
no team paints; COLOR - the colour on the parts), weapons in the slots
=================
*/
static void RobotChoice_SyncRobots( void ) {
	char	list[MAX_CVAR_VALUE_STRING];
	int		index, slot;

	// WALKER 04.12.2026: the squad as the server took it (the equal hangars of a local game,
	// g_robots.c G_RobotSendList), otherwise the own hangar
	trap_Cvar_VariableStringBuffer( "walker_battleRobots", list, sizeof( list ) );
	if ( !list[0] ) {
		trap_Cvar_VariableStringBuffer( "walker_robots", list, sizeof( list ) );
	}
	if ( strcmp( list, choiceInfo.list ) ) {
		Q_strncpyz( choiceInfo.list, list, sizeof( choiceInfo.list ) );
		choiceInfo.numRobots = BG_RobotParseList( list, choiceInfo.robots, ROBOT_HANGAR_SIZE );
	}
	for ( index = 0; index < choiceInfo.numRobots; index++ ) {
		battleRobot_t	*robot = &choiceInfo.robots[index];
		char			model[MAX_QPATH];
		vec3_t			angles;

		Com_sprintf( model, sizeof( model ), "%s/%s", bg_robots[robot->type].model,
			bg_robotPaints[robot->paint >= 0 && robot->paint < ROBOT_PAINTS ? robot->paint : 0] );
		if ( strcmp( model, choiceInfo.loadedModel[index] ) ) {
			Q_strncpyz( choiceInfo.loadedModel[index], model, sizeof( choiceInfo.loadedModel[index] ) );
			VectorClear( angles );
			angles[YAW] = 150;
			memset( &choiceInfo.players[index], 0, sizeof( choiceInfo.players[index] ) );
			UI_PlayerInfo_SetModel( &choiceInfo.players[index], model );
			UI_PlayerInfo_SetInfo( &choiceInfo.players[index], LEGS_IDLE, TORSO_STAND, angles, angles, WP_NONE, qfalse );
		}
		UI_PlayerInfo_SetPaintColor( &choiceInfo.players[index], robot->paint, robot->color );
		for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
			int		weapon = robot->weapons[slot].type;
			choiceInfo.players[index].slotModels[slot] = ( slot < bg_robots[robot->type].numSlots && weapon >= 0 && weapon < RWEAPON_COUNT )
				? choiceInfo.weaponModels[weapon] : 0;
			choiceInfo.players[index].slotBarrels[slot] = ( slot < bg_robots[robot->type].numSlots && weapon >= 0 && weapon < RWEAPON_COUNT )
				? UI_RobotWeaponBarrel( weapon ) : 0;
		}
	}
}


/*
=================
RobotChoice_CardX
=================
*/
static int RobotChoice_CardX( int index ) {
	int		total = choiceInfo.numRobots * CARD_W + ( choiceInfo.numRobots - 1 ) * CARD_GAP;
	return ( SCREEN_WIDTH - total ) / 2 + index * ( CARD_W + CARD_GAP );
}


/*
=================
RobotChoice_Switch

the cards change the robot in the battle (key R)
=================
*/
static qboolean RobotChoice_Switch( void ) {
	return ( choiceInfo.state & ROBOT_CHOICE_SWITCH ) != 0;
}


/*
=================
RobotChoice_Cancel

the change in the battle: the cards close, the robot stays
=================
*/
static void RobotChoice_Cancel( void ) {
	trap_Cmd_ExecuteText( EXEC_APPEND, "robotswitch\n" );
	UI_ForceMenuOff();
}


/*
=================
RobotChoice_Choose
=================
*/
static void RobotChoice_Choose( int index ) {
	if ( index < 0 || index >= choiceInfo.numRobots || RobotChoice_Lost( index ) ) {
		return;
	}
	if ( RobotChoice_Switch() && index == ( ( choiceInfo.state >> ROBOT_CHOICE_INDEX_SHIFT ) & ROBOT_CHOICE_INDEX_MASK ) ) {
		RobotChoice_Cancel();
		return;
	}
	trap_Cmd_ExecuteText( EXEC_APPEND, va( "robot %i\n", index ) );
	trap_S_StartLocalSound( menu_move_sound, CHAN_LOCAL_SOUND );
	UI_ForceMenuOff();
}


/*
=================
RobotChoice_Text
=================
*/
static void RobotChoice_Text( int x, int y, const char *text, int align, float *color ) {
	UI_DrawString( x, y, text, align | UI_TINYFONT, color );
}


/*
=================
RobotChoice_Number

38000 -> "38 000"
=================
*/
static const char *RobotChoice_Number( int value ) {
	static char	buffer[32];
	if ( value >= 1000 ) {
		Com_sprintf( buffer, sizeof( buffer ), "%i %03i", value / 1000, value % 1000 );
	} else {
		Com_sprintf( buffer, sizeof( buffer ), "%i", value );
	}
	return buffer;
}


/*
=================
RobotChoice_DrawCard
=================
*/
static void RobotChoice_DrawCard( int index ) {
	battleRobot_t	*robot = &choiceInfo.robots[index];
	int				x = RobotChoice_CardX( index ), y = CARD_Y;
	int				marked = ( choiceInfo.state >> ROBOT_CHOICE_INDEX_SHIFT ) & ROBOT_CHOICE_INDEX_MASK;
	qboolean		lost = RobotChoice_Lost( index );
	qboolean		hover = !lost && UI_CursorInRect( x, y, CARD_W, CARD_H );
	float			*edge = hover ? colorWhite : ( index == marked && !lost ? choiceAccentColor : choiceEdgeColor );
	int				slot, line = y + PREVIEW_TOP + PREVIEW_H + 4;

	UI_FillRect( x, y, CARD_W, CARD_H, choiceCardColor );
	choiceInfo.players[index].viewAngles[YAW] = choiceInfo.yaw + index * 30;
	choiceInfo.players[index].moveAngles[YAW] = choiceInfo.yaw + index * 30;
	choiceInfo.players[index].legs.yawAngle = choiceInfo.yaw + index * 30;
	choiceInfo.players[index].torso.yawAngle = choiceInfo.yaw + index * 30;
	choiceInfo.players[index].legs.yawing = qfalse;
	choiceInfo.players[index].torso.yawing = qfalse;
	UI_DrawPlayer( x + 4, y + PREVIEW_TOP, CARD_W - 8, PREVIEW_H, &choiceInfo.players[index], uis.realtime / 2 );

	// number, name and level over the robot
	RobotChoice_Text( x + 5, y + 5, va( "%i", index + 1 ), UI_LEFT, choiceAccentColor );
	RobotChoice_Text( x + 16, y + 5, bg_robots[robot->type].title, UI_LEFT, choiceTextColor );
	RobotChoice_Text( x + CARD_W - 5, y + 5, va( "LV %i", robot->level ), UI_RIGHT, choiceDimColor );

	// weapons and structure under it
	for ( slot = 0; slot < bg_robots[robot->type].numSlots; slot++ ) {
		int		weapon = robot->weapons[slot].type;
		if ( weapon < 0 ) {
			RobotChoice_Text( x + 6, line, "-", UI_LEFT, choiceDimColor );
		} else {
			RobotChoice_Text( x + 6, line, bg_robotWeapons[weapon].title, UI_LEFT, choiceTextColor );
			RobotChoice_Text( x + CARD_W - 6, line, va( "LV %i", robot->weapons[slot].level ), UI_RIGHT, choiceDimColor );
		}
		line += 11;
	}
	RobotChoice_Text( x + 6, y + CARD_H - 14, "STRUCTURE", UI_LEFT, choiceDimColor );
	RobotChoice_Text( x + CARD_W - 6, y + CARD_H - 14, RobotChoice_Number( BG_RobotStructure( robot->type, robot->level ) ),
		UI_RIGHT, choiceTextColor );

	if ( lost ) {
		UI_FillRect( x, y, CARD_W, CARD_H, choiceLostColor );
		RobotChoice_Text( x + CARD_W / 2, y + PREVIEW_TOP + PREVIEW_H / 2, "DESTROYED", UI_CENTER, choiceRedColor );
	} else if ( RobotChoice_Switch() && index == marked ) {
		RobotChoice_Text( x + CARD_W / 2, y + PREVIEW_TOP + PREVIEW_H - 4, "IN BATTLE", UI_CENTER, choiceAccentColor );
	}

	// frame: white under the cursor, orange - the robot of the drop without a choice
	UI_FillRect( x, y, CARD_W, 2, edge );
	UI_FillRect( x, y + CARD_H - 2, CARD_W, 2, edge );
	UI_FillRect( x, y, 2, CARD_H, edge );
	UI_FillRect( x + CARD_W - 2, y, 2, CARD_H, edge );
}


/*
=================
RobotChoice_Draw
=================
*/
static void RobotChoice_Draw( void ) {
	char		info[MAX_INFO_STRING];
	int			index, seconds, now = uis.realtime;
	const char	*mode;

	if ( !RobotChoice_ReadState() ) {
		UI_ForceMenuOff();
		return;
	}
	RobotChoice_SyncRobots();
	choiceInfo.yaw = AngleMod( choiceInfo.yaw + ( choiceInfo.lastTime ? ( now - choiceInfo.lastTime ) * 0.001f * TURN_SPEED : 0 ) );
	choiceInfo.lastTime = now;

	UI_FillRect( 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, choiceShadeColor );

	// mode and map on the left, the time to the drop on the right
	trap_GetConfigString( CS_SERVERINFO, info, sizeof( info ) );
	switch ( atoi( Info_ValueForKey( info, "g_gametype" ) ) ) {
	case GT_BEACONS:	mode = "BEACON CAPTURE"; break;
	case GT_TEAM:		mode = "TEAM BATTLE"; break;
	case GT_FFA:		mode = "FREE FOR ALL"; break;
	default:			mode = "BATTLE"; break;
	}
	UI_FillRect( 0, 24, 220, 52, choiceCardColor );
	RobotChoice_Text( 10, 30, "MODE", UI_LEFT, choiceDimColor );
	RobotChoice_Text( 10, 42, mode, UI_LEFT, choiceTextColor );
	RobotChoice_Text( 10, 56, va( "MAP  %s", Info_ValueForKey( info, "mapname" ) ), UI_LEFT, choiceDimColor );

	if ( RobotChoice_Switch() ) {
		RobotChoice_Text( SCREEN_WIDTH - 10, 30, "THE NEW ROBOT", UI_RIGHT, choiceDimColor );
		RobotChoice_Text( SCREEN_WIDTH - 10, 42, "ENTERS AT YOUR BASE", UI_RIGHT, choiceTextColor );
		UI_DrawString( SCREEN_WIDTH / 2, 84, "CHANGE ROBOT", UI_CENTER | UI_SMALLFONT, choiceAccentColor );
	} else {
		seconds = ( choiceInfo.state >> ROBOT_CHOICE_SECONDS_SHIFT ) & ROBOT_CHOICE_SECONDS_MASK;
		RobotChoice_Text( SCREEN_WIDTH - 10, 30, ( choiceInfo.state & ROBOT_CHOICE_WAITING ) ? "DROP IN" : "NEXT ROBOT IN",
			UI_RIGHT, choiceDimColor );
		UI_DrawString( SCREEN_WIDTH - 10, 42, va( "%i", seconds ), UI_RIGHT | UI_BIGFONT, choiceTextColor );
		UI_DrawString( SCREEN_WIDTH / 2, 84, "CHOOSE A ROBOT", UI_CENTER | UI_SMALLFONT, choiceAccentColor );
	}

	for ( index = 0; index < choiceInfo.numRobots; index++ ) {
		RobotChoice_DrawCard( index );
	}

	RobotChoice_Text( SCREEN_WIDTH / 2, CARD_Y + CARD_H + 16, RobotChoice_Switch()
		? "click a robot or press its number    R or ESC: stay on this one"
		: "click a robot or press its number    ENTER: the marked one    ESC: menu", UI_CENTER, choiceDimColor );
}


/*
=================
RobotChoice_Key
=================
*/
static sfxHandle_t RobotChoice_Key( int key ) {
	int		index;

	switch ( key ) {
	case K_MOUSE1:
		for ( index = 0; index < choiceInfo.numRobots; index++ ) {
			if ( UI_CursorInRect( RobotChoice_CardX( index ), CARD_Y, CARD_W, CARD_H ) ) {
				RobotChoice_Choose( index );
				break;
			}
		}
		return 0;
	case K_ENTER:
	case K_KP_ENTER:
		RobotChoice_Choose( ( choiceInfo.state >> ROBOT_CHOICE_INDEX_SHIFT ) & ROBOT_CHOICE_INDEX_MASK );
		return 0;
	case K_ESCAPE:
		if ( RobotChoice_Switch() ) {
			RobotChoice_Cancel();
		} else {
			UI_InGameMenu();
		}
		return 0;
	case 'r':
	case 'R':
		if ( RobotChoice_Switch() ) {
			RobotChoice_Cancel();
		}
		return 0;
	}
	if ( key >= '1' && key < '1' + ROBOT_HANGAR_SIZE ) {
		RobotChoice_Choose( key - '1' );
	}
	return 0;
}


/*
=================
UI_RobotChoiceMenu
=================
*/
void UI_RobotChoiceMenu( void ) {
	int		index;

	if ( uis.activemenu == &choiceInfo.menu || !RobotChoice_ReadState() ) {
		return;
	}
	choiceInfo.menu.fullscreen = qfalse;
	choiceInfo.menu.wrapAround = qtrue;
	choiceInfo.menu.draw = RobotChoice_Draw;
	choiceInfo.menu.key = RobotChoice_Key;
	choiceInfo.menu.nitems = 0;
	for ( index = 0; index < RWEAPON_COUNT; index++ ) {
		if ( !choiceInfo.weaponModels[index] ) {
			choiceInfo.weaponModels[index] = trap_R_RegisterModel( va( "models/robotweapons/%s.md3", bg_robotWeapons[index].id ) );
		}
	}
	choiceInfo.lastTime = 0;
	RobotChoice_SyncRobots();
	UI_PushMenu( &choiceInfo.menu );
	trap_Key_SetCatcher( KEYCATCH_UI );
}
