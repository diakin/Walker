/*
===========================================================================
WALKER: hangar.

The robots of the pilot account stand in five bays along the bottom of the
screen; an empty bay sells a new robot. The selected robot is shown large on the
left with the weapons in its slots and can be turned around every axis: drag
with the left mouse button (left/right - turn, up/down - tilt), drag with the
right button (roll), arrow keys and PgUp/PgDn; the key light (LIGHT: ON, with
shadows of the parts on each other and on the floor) moves with the middle
button or Shift and the left one; HOME or "RESET VIEW" puts it
back, the wheel zooms. With the key light on, the top left corner of the preview
has two sliders - the strength of the key light and of the ambient light (the
shadows are as dark as the ambient light is weak) - and a dial seen from above with
the camera at the bottom: the arrow goes from the light to the robot, dragging in
the dial puts the light there (at the rim low, at the centre overhead).

On the right: the characteristics of the robot, its weapon slots (a slot takes
a weapon of its class: light, medium or heavy, bg_robots.c) and the selected
slot's weapon. CHANGE WEAPON lists the weapons of that class the pilot owns
(free ones and those on other robots: taking one moves it here) and the ones
the shop sells. Robots and weapons are upgraded separately for development
points; an upgrade takes real time (10 minutes on the first levels to 24 hours
on the last) and can be finished at once for currency. A robot goes into
battles when neither it nor one of its weapons is being upgraded (ui_account.c).

02.12.2026: selling. SELL next to the robot's UPGRADE sells the robot of the bay (its
weapons go to the weapon store; not the last robot of the hangar, not during its
upgrade); SELL next to CHANGE sells the weapon of the selected slot (not during its
upgrade). The pilot gets SELL_SHARE percent of what he paid for it in the shop (account
"paid"): what came free - the first K7, the robots of ui_testHangar and of the free shop
(ui_shopFree), the weapons a robot comes with, everything owned before 02.12.2026 - sells
for nothing, otherwise the free robots of the test hangar would be an endless source of
credits. Both ask first (UI_ConfirmMenu) with the sum. Upgrades bought for points are
not paid back.

Layout (virtual 640x480): top bar with the pilot and his money, preview on the
left, panel on the right, bays, bottom bar with BACK. Texts use the small 6x12
font (UI_TINYFONT); buttons are drawn by Hangar_DrawButton.

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/

#include "ui_local.h"

#define ART_BACKGROUND		"menu/art/hangar"
#define ART_BAY				"menu/art/maps_select"
#define ART_BAY_SELECTED	"menu/art/maps_selected"

#define MAX_BAYS			ROBOT_HANGAR_SIZE
// WALKER 02.12.2026: every owned weapon of the class, the ones to buy and "take out"; the
// list pages by MAX_CARDS (it held 6 rows, 3 of them owned: a weapon taken off a robot could
// fall out of the list)
#define MAX_CHOICES			( MAX_ACCOUNT_WEAPONS + RWEAPON_COUNT + 1 )
#define MAX_CARDS			6		// WALKER 30.11.2026: cards of the horizontal list (weapons, storage, shop)

#define ID_BACK				10
#define ID_AUTOROTATE		12
#define ID_RESETVIEW		13
#define ID_LIGHT			21
#define ID_WEAPONS_SHOWN	22		// WALKER 30.11.2026: weapons on the robot or not
#define ID_VIEW_WEAPON		23		// the weapon of the selected slot alone
#define ID_UPGRADE_ROBOT	14
#define ID_UPGRADE_WEAPON	15
#define ID_CHANGE_WEAPON	16
#define ID_BUY				17
#define ID_SHOP_PREV		18
#define ID_SHOP_NEXT		19
#define ID_CHOOSE_BACK		20
#define ID_STORAGE			24		// WALKER 30.11.2026: the robot storage list
#define ID_SHOP				25		// the robot shop list
#define ID_PAINT			26		// WALKER 01.12.2026: the paint of the selected robot
#define ID_SELL_ROBOT		27		// WALKER 02.12.2026: selling the robot of the bay
#define ID_SELL_WEAPON		28		// and the weapon of the selected slot
#define ID_CHANGE_ROBOT		29		// WALKER 03.12.2026: the robot of the bay from the storage
#define ID_STRIP_PREV		90		// WALKER 02.12.2026: the pages of the weapon list
#define ID_STRIP_NEXT		91		// (27, 28 - selling; 30.., 40.., 60.. - slots, cards, bays)
#define ID_STORAGE_ROBOTS	92		// WALKER 03.12.2026: the sections of the storage
#define ID_STORAGE_WEAPONS	93
#define ID_SLOT0			30
#define ID_CARD0			40
#define ID_BAY0				60

#define ZOOM_STEP			1.12f	// one wheel notch
#define ZOOM_MIN			0.6f
#define ZOOM_MAX			4.0f	// the zoom narrows the field of view (ui_players.c, UI_ZoomView)
#define PAN_LIMIT			1.2f	// WALKER 30.11.2026: the shift, half widths of the view at zoom 1
#define PAN_KEY_STEP		0.1f
#define PITCH_LIMIT			160.0f	// WALKER 30.11.2026: the tilt (horizontal axis) stops at +-160 degrees
#define DRAG_SPEED			1.2f	// degrees per virtual pixel of mouse travel
#define LIGHT_DEFAULT_YAW	40		// the key light: from the camera's right, above
#define LIGHT_DEFAULT_PITCH	50
#define LIGHT_MIN_PITCH		25
#define LIGHT_MAX_PITCH		88

// light controls in the top left corner of the preview (with LIGHT: ON)
#define LIGHTUI_X			( PREVIEW_X + 7 )
#define LIGHTUI_Y			( PREVIEW_Y + 7 )
#define LIGHTUI_W			64
#define SLIDER_W			42
#define SLIDER_H			4
#define SLIDER_KEY_Y		( LIGHTUI_Y + 11 )
#define SLIDER_AMBIENT_Y	( LIGHTUI_Y + 29 )
#define DIAL_X				( LIGHTUI_X + LIGHTUI_W / 2 )
#define DIAL_Y				( LIGHTUI_Y + 58 )
#define DIAL_R				13
#define LIGHT_NONE			0
#define LIGHT_KEY			1		// dragging the key light slider
#define LIGHT_AMBIENT		2
#define LIGHT_DIAL			3
#define TURN_SPEED			20.0f	// degrees per second of the automatic turn
#define KEY_STEP			10.0f

#define TOPBAR_H			22

// WALKER 30.11.2026: the layout. Big preview on the left with a row of view buttons at
// its bottom; on the right a narrow column: the robot panel (characteristics, upgrade or
// buy) and lower the weapon panel (slots with large weapon avatars, the selected weapon,
// its upgrade and change); along the very bottom BACK, the bays and under the column the
// STORAGE (blue) and SHOP (dark red) buttons. Weapon list, storage and shop open as a
// horizontal row of cards over the bottom of the preview
#define PREVIEW_X			8
#define PREVIEW_Y			26
#define PREVIEW_W			492
#define PREVIEW_H			372
#define PREVIEW_BOTTOM		( PREVIEW_Y + PREVIEW_H )
// WALKER 03.12.2026: the buttons of the view (turn, reset, light, weapons, weapon alone) in a
// column at the left of the preview, under the light panel (a row under the preview before)
#define CONTROLS_X			( PREVIEW_X + 2 )
#define CONTROLS_Y			( PREVIEW_Y + 95 )
#define CONTROL_W			74
#define CONTROL_H			14
#define CONTROL_STEP		17
#define HINTS_Y				( PREVIEW_Y + 3 )	// the one line of the mouse hints
// the PAINT button in the top right corner, over the colour panel
#define PAINT_W				76
#define PAINT_X				( PREVIEW_X + PREVIEW_W - PAINT_W - 6 )
#define PAINT_Y				( PREVIEW_Y + 14 )

// panels
#define PANEL_X				508
#define PANEL_W				124
#define PANEL_PAD			6
#define LINE				11
#define BUTTON_H			16
#define BUTTON2_H			24		// a button with the detail under the label
#define VALUE_X				( PANEL_X + 80 )	// right edge of the values, the gain at the panel edge
// WALKER 03.12.2026: the panel title ROBOTS, the name under it; UPGRADE, then CHANGE and SELL
// (as the weapons have)
#define ROBOT_PANEL_Y		PREVIEW_Y
#define ROBOT_PANEL_H		153
#define ROBOT_NAME_Y		( ROBOT_PANEL_Y + 20 )
#define ROBOT_BUTTON_Y		( ROBOT_PANEL_Y + 105 )
#define ROBOT_CHANGE_Y		( ROBOT_BUTTON_Y + BUTTON2_H + 3 )
#define WEAPON_PANEL_Y		( ROBOT_PANEL_Y + ROBOT_PANEL_H + 4 )
#define WEAPON_PANEL_H		( PREVIEW_Y + PREVIEW_H - WEAPON_PANEL_Y )
#define SLOTS_Y				( WEAPON_PANEL_Y + 20 )	// first slot row, under the panel title
#define WEAPON_LINES		5		// DMG, RATE, RANGE, AMMO, RELOAD (Hangar_DrawWeaponLines)
#define SELL_W				34		// WALKER 02.12.2026: the SELL buttons at the right of UPGRADE and CHANGE
#define SELL_SHARE			50		// percent of the price paid back

// bays, storage and shop buttons
// WALKER 03.12.2026: the bays as wide as the cards of the lists and in their columns (a card
// over each bay); the first column has BACK
#define BAY_Y				406
#define BAY_W				CARD_W
#define BAY_H				68
#define BAY_GAP				CARD_GAP
#define BACK_X				( STRIP_X + 4 )
#define BAYS_X				( BACK_X + CARD_W + CARD_GAP )
#define STORE_BUTTON_H		30

// the horizontal list of cards
#define STRIP_NONE			0
#define STRIP_WEAPONS		1		// the weapons for the selected slot
#define STRIP_STORAGE		2		// its section: storageSection
#define STRIP_SHOP			3		// its section: shopSection
#define SECTION_ROBOTS		0		// WALKER 03.12.2026: the sections of the storage and the shop
#define SECTION_WEAPONS		1
#define STRIP_X				( PREVIEW_X + 4 )
#define STRIP_W				( PREVIEW_W - 8 )
#define CARD_H				84
#define SHOP_CARD_H			64		// WALKER 03.12.2026: the shop and the storage - one line under the picture
#define CARD_HEIGHT			( hangarMenuInfo.strip == STRIP_SHOP || hangarMenuInfo.strip == STRIP_STORAGE ? SHOP_CARD_H : CARD_H )
#define CARD_GAP			4
#define CARD_W				( ( STRIP_W - 8 - ( MAX_CARDS - 1 ) * CARD_GAP ) / MAX_CARDS )
#define STRIP_H				( CARD_HEIGHT + 22 )
#define STRIP_Y				( PREVIEW_BOTTOM - 4 - STRIP_H )
#define TAB_X				( STRIP_X + 56 )	// ROBOTS and WEAPONS after the title STORAGE or SHOP
#define TAB_ROBOTS_W		46
#define TAB_WEAPONS_W		52
#define CARDS_Y				( STRIP_Y + 17 )

#define STYLE_PLAIN			0
#define STYLE_STORAGE		1		// bright blue, white letters
#define STYLE_SHOP			2		// dark red, white letters

#define CHOICE_EMPTY		0		// take the weapon out of the slot
#define CHOICE_OWN			1		// value: weapon of the pilot
#define CHOICE_BUY			2		// value: weapon type

typedef struct {
	menubitmap_s	item;			// first: the menu code sees a bitmap item
	char			label[48];
	char			detail[48];		// right-aligned part (cost, time), may be empty
	qboolean		enabled;		// enough points / credits: bright, otherwise dim
	qboolean		marked;			// the selected one of a group (slot)
	int				avatar;			// WALKER 30.11.2026: weapon type + 1 drawn on the left, 0 none
	int				style;			// STYLE_PLAIN, STYLE_STORAGE, STYLE_SHOP
	char			corner[16];		// WALKER 04.12.2026: a slot of the grid - the class in its corner
} hangarButton_t;

typedef struct {
	menuframework_s	menu;
	menubitmap_s	preview;
	menubitmap_s	bays[MAX_BAYS];
	hangarButton_t	back;
	hangarButton_t	autoRotate;
	hangarButton_t	resetView;
	hangarButton_t	light;
	hangarButton_t	weaponsShown;
	hangarButton_t	viewWeapon;
	hangarButton_t	paint;
	hangarButton_t	slots[ROBOT_MAX_SLOTS];
	hangarButton_t	upgradeRobot;
	hangarButton_t	upgradeWeapon;
	hangarButton_t	changeWeapon;
	hangarButton_t	buy;
	hangarButton_t	sellRobot;
	hangarButton_t	sellWeapon;
	hangarButton_t	changeRobot;	// WALKER 03.12.2026: the storage robots for the bay
	int				sellBay;		// the sale waiting for the answer of the confirmation
	int				sellWeaponIndex;	// weapon index, -1 - a robot is sold
	hangarButton_t	shopPrev;
	hangarButton_t	shopNext;
	hangarButton_t	storage;
	hangarButton_t	shop;
	menubitmap_s	stripFrame;		// the background of the card list (drawn before the cards)
	hangarButton_t	cards[MAX_CARDS];
	hangarButton_t	stripClose;
	hangarButton_t	stripPrev, stripNext;	// WALKER 02.12.2026: the pages of a list
	hangarButton_t	storageRobots, storageWeapons;	// WALKER 03.12.2026: the sections of the storage
	int				storageSection;	// SECTION_ROBOTS, SECTION_WEAPONS
	int				shopSection;	// the same for the shop
	int				stripOffset;	// the first choice on the cards
	int				stripKey;		// the bay, slot and list the offset belongs to

	int				choiceKind[MAX_CHOICES];
	int				choiceValue[MAX_CHOICES];	// also the weapons of the storage section WEAPONS
	int				numChoices;

	playerInfo_t	players[MAX_BAYS];
	playerInfo_t	shopPlayer;
	playerInfo_t	storedPlayers[MAX_CARDS];	// WALKER 03.12.2026: the storage robots on the cards of the page
	int				storedLoaded[MAX_CARDS];	// robot index, type and paint loaded there, -1 none
	playerInfo_t	shopPlayers[ROBOT_COUNT];	// the cards of the shop list
	qboolean		shopPlayersLoaded;
	qhandle_t		weaponModels[RWEAPON_COUNT];
	int				shopType;		// robot shown in an empty bay
	int				shopLoaded;		// type loaded into shopPlayer, -1 none
	int				loadedType[MAX_BAYS];
	int				selected;		// bay
	int				selectedSlot;
	int				strip;			// STRIP_*: the open list of cards
	int				numCards;
	qboolean		weaponView;		// WALKER 30.11.2026: the preview shows the slot's weapon alone
	float			previewYaw;
	float			previewPitch;
	float			previewRoll;
	float			previewZoom;
	float			previewPanX;	// WALKER 30.11.2026: the shift, half widths of the view at zoom 1
	float			previewPanY;
	float			bayYaw;
	int				lastTime;
	qboolean		dragging;		// left button: turn and tilt
	qboolean		rolling;		// right button: roll
	qboolean		panning;		// Ctrl + left button: the shift
	qboolean		lighting;		// middle button or Shift + left: the key light
	float			lightYaw;
	float			lightPitch;
	int				lightControl;	// LIGHT_KEY, LIGHT_AMBIENT, LIGHT_DIAL: dragging it
	int				pickerControl;	// WALKER 01.12.2026: PICKER_RED.. - dragging that slider of the colour
	qboolean		pickerChanged;	// the colour moved: the account is saved when the button is let go
	float			dragLastX;
	float			dragLastY;
	qhandle_t		backgroundShader;
	qhandle_t		bayShader;
	qhandle_t		baySelectedShader;

	char			message[96];
} hangarMenuInfo_t;

static hangarMenuInfo_t	hangarMenuInfo;

static vec4_t hangarDimColor = { 0.55f, 0.62f, 0.66f, 1.00f };
static vec4_t hangarTextColor = { 0.88f, 0.90f, 0.92f, 1.00f };
static vec4_t hangarAccentColor = { 1.00f, 0.55f, 0.15f, 1.00f };
static vec4_t hangarPanelColor = { 0.0f, 0.0f, 0.0f, 0.60f };
static vec4_t hangarBarColor = { 0.0f, 0.0f, 0.0f, 0.70f };
static vec4_t hangarRuleColor = { 0.55f, 0.62f, 0.66f, 0.35f };
static vec4_t hangarGreenColor = { 0.45f, 1.0f, 0.45f, 1.0f };
static vec4_t hangarMoneyColor = { 1.0f, 0.85f, 0.30f, 1.0f };
static vec4_t hangarButtonColor = { 0.06f, 0.08f, 0.10f, 0.85f };
static vec4_t hangarButtonFocusColor = { 0.30f, 0.15f, 0.04f, 0.90f };
static vec4_t hangarButtonMarkedColor = { 0.16f, 0.10f, 0.04f, 0.90f };
static vec4_t hangarBorderColor = { 0.40f, 0.46f, 0.50f, 1.0f };
static vec4_t hangarStorageColor = { 0.10f, 0.32f, 0.85f, 0.95f };
static vec4_t hangarStorageFocusColor = { 0.22f, 0.48f, 1.00f, 1.0f };
static vec4_t hangarShopColor = { 0.50f, 0.05f, 0.05f, 0.95f };
static vec4_t hangarShopFocusColor = { 0.72f, 0.10f, 0.08f, 1.0f };
static vec4_t hangarStripColor = { 0.0f, 0.0f, 0.0f, 0.80f };


/*
=================
Hangar_Duration
=================
*/
static const char *Hangar_Duration( int seconds ) {
	if ( seconds < 0 ) {
		seconds = 0;
	}
	if ( seconds >= 3600 ) {
		return va( "%ih %02im", seconds / 3600, ( seconds / 60 ) % 60 );
	}
	return va( "%im %02is", seconds / 60, seconds % 60 );
}


/*
=================
Hangar_DurationShort

WALKER 02.12.2026: "10m", "2h 30m", "24h" - for the robot's UPGRADE, narrower since SELL
stands beside it
=================
*/
static const char *Hangar_DurationShort( int seconds ) {
	int		minutes = ( seconds < 0 ? 0 : seconds + 59 ) / 60;

	if ( minutes < 60 ) {
		return va( "%im", minutes );
	}
	if ( minutes % 60 == 0 ) {
		return va( "%ih", minutes / 60 );
	}
	return va( "%ih %im", minutes / 60, minutes % 60 );
}


/*
=================
Hangar_Number

12345 -> "12 345"
=================
*/
static const char *Hangar_Number( int value ) {
	// own rotating buffers: va() has only two, and one line of the panel
	// formats up to three numbers (value, "+" and the gain)
	static char	buffers[4][32];
	static int	current;
	char		*text = buffers[current];

	current = ( current + 1 ) & 3;
	if ( value >= 1000 ) {
		Com_sprintf( text, sizeof( buffers[0] ), "%i %03i", value / 1000, value % 1000 );
	} else {
		Com_sprintf( text, sizeof( buffers[0] ), "%i", value );
	}
	return text;
}


/*
=================
Hangar_FaceYaw

points the whole robot (legs, torso, head) at one angle, without the swing
the player preview normally uses
=================
*/
static void Hangar_FaceYaw( playerInfo_t *player, float yaw ) {
	player->viewAngles[YAW] = yaw;
	player->moveAngles[YAW] = yaw;
	player->legs.yawAngle = yaw;
	player->torso.yawAngle = yaw;
	player->legs.yawing = qfalse;
	player->torso.yawing = qfalse;
}


/*
=================
Hangar_SetPlayer
=================
*/
static void Hangar_SetPlayer( playerInfo_t *player, int type, int paint, int color ) {
	vec3_t	angles;

	VectorClear( angles );
	angles[YAW] = 150;
	memset( player, 0, sizeof( *player ) );
	// 01.12.2026: with the paint chosen for the robot ("walker/desert")
	UI_PlayerInfo_SetModel( player, va( "%s/%s", bg_robots[type].model,
		bg_robotPaints[paint > 0 && paint < ROBOT_PAINTS ? paint : 0] ) );
	UI_PlayerInfo_SetPaintColor( player, paint, color );
	UI_PlayerInfo_SetInfo( player, LEGS_IDLE, TORSO_STAND, angles, angles, WP_NONE, qfalse );
}


/*
=================
Hangar_SelectedRobot

NULL: an empty bay is selected (the shop)
=================
*/
static accountRobot_t *Hangar_SelectedRobot( void ) {
	if ( hangarMenuInfo.selected < uiAccount.numRobots ) {
		return &uiAccount.robots[hangarMenuInfo.selected];
	}
	return NULL;
}


/*
=================
Hangar_SlotWeapon

weapon of the pilot in a slot of the selected robot, NULL when empty
=================
*/
static accountWeapon_t *Hangar_SlotWeapon( int slot ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();

	if ( !robot || slot < 0 || slot >= bg_robots[robot->type].numSlots ) {
		return NULL;
	}
	if ( robot->slots[slot] < 0 || robot->slots[slot] >= uiAccount.numWeapons ) {
		return NULL;
	}
	return &uiAccount.weapons[robot->slots[slot]];
}


/*
=================
Hangar_ArmPlayer

puts the weapons of a robot of the account on its model
=================
*/
static void Hangar_ArmPlayer( playerInfo_t *player, const accountRobot_t *robot ) {
	int		slot;

	for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
		int		weapon = robot->slots[slot];
		qboolean	valid = weapon >= 0 && weapon < uiAccount.numWeapons;

		player->slotModels[slot] = valid ? hangarMenuInfo.weaponModels[uiAccount.weapons[weapon].type] : 0;
		player->slotBarrels[slot] = valid ? UI_RobotWeaponBarrel( uiAccount.weapons[weapon].type ) : 0;
	}
}

static void Hangar_ArmDefault( playerInfo_t *player, int type ) {
	int		slot;

	for ( slot = 0; slot < bg_robots[type].numSlots; slot++ ) {
		player->slotModels[slot] = hangarMenuInfo.weaponModels[bg_robots[type].defaultWeapon[slot]];
		player->slotBarrels[slot] = UI_RobotWeaponBarrel( bg_robots[type].defaultWeapon[slot] );
	}
}


/*
=================
Hangar_SyncModels

loads the models of the robots that came or changed (bays, storage, shop) and puts
the weapons of their slots on them
=================
*/
static void Hangar_SyncModels( void ) {
	int		index, type, key;

	// loadedType and storedLoaded keep the type and the paint (01.12.2026): a new paint
	// reloads the model
	for ( index = 0; index < MAX_BAYS; index++ ) {
		type = index < uiAccount.numRobots ? uiAccount.robots[index].type : -1;
		key = type >= 0 ? type * ROBOT_PAINTS + uiAccount.robots[index].paint : -1;
		if ( type >= 0 && hangarMenuInfo.loadedType[index] != key ) {
			Hangar_SetPlayer( &hangarMenuInfo.players[index], type, uiAccount.robots[index].paint, uiAccount.robots[index].color );
			hangarMenuInfo.loadedType[index] = key;
		}
		if ( type < 0 ) {
			hangarMenuInfo.loadedType[index] = -1;
			continue;
		}
		// the colour of the COLOR paint changes without a new model (the picker)
		UI_PlayerInfo_SetPaintColor( &hangarMenuInfo.players[index], uiAccount.robots[index].paint, uiAccount.robots[index].color );
		Hangar_ArmPlayer( &hangarMenuInfo.players[index], &uiAccount.robots[index] );
	}
	// WALKER 03.12.2026: the storage has no limit - only the robots on the cards of the open
	// page are loaded (the key: the robot index, its type and paint)
	for ( index = 0; index < MAX_CARDS; index++ ) {
		accountRobot_t	*stored;
		int				storedIndex = hangarMenuInfo.stripOffset + index;

		if ( hangarMenuInfo.strip != STRIP_STORAGE || hangarMenuInfo.storageSection != SECTION_ROBOTS
			|| storedIndex >= uiAccount.numStored ) {
			hangarMenuInfo.storedLoaded[index] = -1;
			continue;
		}
		stored = &uiAccount.stored[storedIndex];
		key = ( storedIndex * ROBOT_COUNT + stored->type ) * ROBOT_PAINTS + stored->paint;
		if ( hangarMenuInfo.storedLoaded[index] != key ) {
			Hangar_SetPlayer( &hangarMenuInfo.storedPlayers[index], stored->type, stored->paint, stored->color );
			hangarMenuInfo.storedLoaded[index] = key;
		}
		UI_PlayerInfo_SetPaintColor( &hangarMenuInfo.storedPlayers[index], stored->paint, stored->color );
		Hangar_ArmPlayer( &hangarMenuInfo.storedPlayers[index], stored );
	}
	if ( !hangarMenuInfo.shopPlayersLoaded ) {
		for ( type = 0; type < ROBOT_COUNT; type++ ) {
			Hangar_SetPlayer( &hangarMenuInfo.shopPlayers[type], type, 0, 0 );
			Hangar_ArmDefault( &hangarMenuInfo.shopPlayers[type], type );
		}
		hangarMenuInfo.shopPlayersLoaded = qtrue;
	}
	if ( hangarMenuInfo.shopLoaded != hangarMenuInfo.shopType ) {
		Hangar_SetPlayer( &hangarMenuInfo.shopPlayer, hangarMenuInfo.shopType, 0, 0 );
		hangarMenuInfo.shopLoaded = hangarMenuInfo.shopType;
		Hangar_ArmDefault( &hangarMenuInfo.shopPlayer, hangarMenuInfo.shopType );
	}
}


/*
=================
Hangar_RobotPrice

WALKER 30.11.2026: robots of the shop are free for now (cvar ui_shopFree, 1 by default)
=================
*/
static int Hangar_RobotPrice( int type ) {
	if ( UI_AccountFree() ) {
		return 0;		// WALKER 04.12.2026: a local pilot takes everything for nothing
	}
	return trap_Cvar_VariableValue( "ui_shopFree" ) ? 0 : bg_robots[type].price;
}

/*
=================
Hangar_WeaponPrice

WALKER 04.12.2026: a local pilot takes the weapons for nothing too
=================
*/
static int Hangar_WeaponPrice( int type ) {
	return UI_AccountFree() ? 0 : bg_robotWeapons[type].price;
}

/*
=================
Hangar_SellPrice

WALKER 02.12.2026: SELL_SHARE percent of what was paid (what came free sells for nothing)
=================
*/
static int Hangar_SellPrice( int paid ) {
	return paid * SELL_SHARE / 100;
}

/*
=================
Hangar_Show
=================
*/
static void Hangar_Show( hangarButton_t *button, qboolean show ) {
	if ( show ) {
		button->item.generic.flags &= ~( QMF_HIDDEN | QMF_INACTIVE );
	} else {
		button->item.generic.flags |= QMF_HIDDEN | QMF_INACTIVE;
	}
}


/*
=================
Hangar_SetButton
=================
*/
static void Hangar_SetButton( hangarButton_t *button, const char *label, const char *detail, qboolean enabled ) {
	Q_strncpyz( button->label, label, sizeof( button->label ) );
	Q_strncpyz( button->detail, detail, sizeof( button->detail ) );
	button->enabled = enabled;
	button->avatar = 0;
	Hangar_Show( button, qtrue );
}


/*
=================
Hangar_PlaceButton

moves a button inside the panel (its row depends on the robot)
=================
*/
static void Hangar_PlaceButton( hangarButton_t *button, int y ) {
	button->item.generic.y = y;
	button->item.generic.top = y;
	button->item.generic.bottom = y + button->item.height;
}

static void Hangar_PlaceSized( hangarButton_t *button, int y, int height ) {
	button->item.height = height;
	Hangar_PlaceButton( button, y );
}


/*
=================
Hangar_DetailsY / Hangar_ActionsY

rows under the slots: the weapon of the selected slot, then the actions
=================
*/
// WALKER 04.12.2026: three and four slots - a grid of two columns (four in one column did
// not fit the panel: 17 units a slot)
static qboolean Hangar_SlotGrid( int numSlots ) {
	return numSlots >= 3;
}

static int Hangar_SlotHeight( int numSlots ) {
	// 30.11.2026: lower than before - the weapon has five rows now (magazine, reload)
	// 03.12.2026: the robot panel took two rows (ROBOTS, CHANGE) - lower slots
	return Hangar_SlotGrid( numSlots ) ? 34 : 36;
}

static int Hangar_SlotRows( int numSlots ) {
	return Hangar_SlotGrid( numSlots ) ? ( numSlots + 1 ) / 2 : numSlots;
}

static int Hangar_DetailsY( int numSlots ) {
	return SLOTS_Y + Hangar_SlotRows( numSlots ) * ( Hangar_SlotHeight( numSlots ) + 3 ) + 4;
}

/*
=================
Hangar_PlaceSlot

a slot button: one under another (one, two slots) or in a grid of two columns, the
compact card - the class in the corner, the name and the level under the avatar
=================
*/
static void Hangar_PlaceSlot( int index, int numSlots, const char *className, const char *name, int level, const char *detail ) {
	hangarButton_t	*button = &hangarMenuInfo.slots[index];
	int				height = Hangar_SlotHeight( numSlots ), width = PANEL_W - 2 * PANEL_PAD;
	int				x = PANEL_X + PANEL_PAD, row = index, column = 0;

	if ( Hangar_SlotGrid( numSlots ) ) {
		width = ( width - 3 ) / 2;
		row = index / 2;
		column = index % 2;
		x += column * ( width + 3 );
		Hangar_SetButton( button, level > 0 ? va( "%s %i", name, level ) : name, detail, button->enabled );
		Q_strncpyz( button->corner, className, sizeof( button->corner ) );
	} else {
		Hangar_SetButton( button, level > 0 ? va( "%s  %s  LV %i", className, name, level ) : va( "%s  %s", className, name ),
			detail, button->enabled );
		button->corner[0] = 0;
	}
	button->item.generic.x = x;
	button->item.width = width;
	button->item.generic.left = x;
	button->item.generic.right = x + width;
	Hangar_PlaceSized( button, SLOTS_Y + row * ( height + 3 ), height );
}

static int Hangar_ActionsY( int numSlots ) {
	return Hangar_DetailsY( numSlots ) + WEAPON_LINES * LINE + 8;
}


/*
=================
Hangar_BuildChoices

the weapon list of the selected slot (WALKER 02.12.2026: all of it, by pages): "take out"
when the slot has a weapon, the owned weapons of its class not mounted anywhere, the ones to
buy, then the owned ones on storage robots and on other bays (a click takes them off there)
=================
*/
static void Hangar_AddChoice( int kind, int value ) {
	if ( hangarMenuInfo.numChoices < MAX_CHOICES ) {
		hangarMenuInfo.choiceKind[hangarMenuInfo.numChoices] = kind;
		hangarMenuInfo.choiceValue[hangarMenuInfo.numChoices] = value;
		hangarMenuInfo.numChoices++;
	}
}

static void Hangar_BuildChoices( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	int				weaponClass, index, current, group;

	hangarMenuInfo.numChoices = 0;
	if ( !robot ) {
		return;
	}
	weaponClass = bg_robots[robot->type].slotClass[hangarMenuInfo.selectedSlot];
	current = robot->slots[hangarMenuInfo.selectedSlot];
	if ( current >= 0 ) {
		Hangar_AddChoice( CHOICE_EMPTY, 0 );
	}
	// 0 - in the store, 1 - the buy cards, 2 - on storage robots, 3 - on other bays
	for ( group = 0; group < 4; group++ ) {
		if ( group == 1 ) {
			for ( index = 0; index < RWEAPON_COUNT; index++ ) {
				if ( bg_robotWeapons[index].weaponClass == weaponClass ) {
					Hangar_AddChoice( CHOICE_BUY, index );
				}
			}
			continue;
		}
		for ( index = 0; index < uiAccount.numWeapons; index++ ) {
			accountRobot_t	*carrier;
			int				slot, storedIndex, weaponGroup;

			if ( index == current || bg_robotWeapons[uiAccount.weapons[index].type].weaponClass != weaponClass ) {
				continue;
			}
			carrier = UI_AccountWeaponCarrier( index, &slot, &storedIndex );
			weaponGroup = !carrier ? 0 : ( storedIndex >= 0 ? 2 : 3 );
			if ( weaponGroup == group ) {
				Hangar_AddChoice( CHOICE_OWN, index );
			}
		}
	}
}


/*
=================
Hangar_Section, Hangar_SetSection

WALKER 03.12.2026: the section (ROBOTS, WEAPONS) of the open storage or shop
=================
*/
static int Hangar_Section( void ) {
	if ( hangarMenuInfo.strip == STRIP_SHOP ) {
		return hangarMenuInfo.shopSection;
	}
	return hangarMenuInfo.strip == STRIP_STORAGE ? hangarMenuInfo.storageSection : SECTION_ROBOTS;
}

static void Hangar_SetSection( int section ) {
	if ( hangarMenuInfo.strip == STRIP_SHOP ) {
		hangarMenuInfo.shopSection = section;
	} else {
		hangarMenuInfo.storageSection = section;
	}
}


/*
=================
Hangar_LayoutStrip

the card list stands on the bottom of the preview; its height depends on the list (the
shop cards are lower)
=================
*/
static void Hangar_LayoutStrip( void ) {
	int		index;

	hangarMenuInfo.stripFrame.height = STRIP_H;
	hangarMenuInfo.stripFrame.generic.y = STRIP_Y;
	hangarMenuInfo.stripFrame.generic.top = STRIP_Y;
	hangarMenuInfo.stripFrame.generic.bottom = STRIP_Y + STRIP_H;
	for ( index = 0; index < MAX_CARDS; index++ ) {
		Hangar_PlaceSized( &hangarMenuInfo.cards[index], CARDS_Y, CARD_HEIGHT );
	}
	Hangar_PlaceButton( &hangarMenuInfo.stripClose, STRIP_Y + 3 );
	Hangar_PlaceButton( &hangarMenuInfo.stripPrev, STRIP_Y + 3 );
	Hangar_PlaceButton( &hangarMenuInfo.stripNext, STRIP_Y + 3 );
	Hangar_PlaceButton( &hangarMenuInfo.storageRobots, STRIP_Y + 3 );
	Hangar_PlaceButton( &hangarMenuInfo.storageWeapons, STRIP_Y + 3 );
}


/*
=================
Hangar_BuildStoreWeapons

WALKER 03.12.2026: the section WEAPONS of the storage - the weapons of the pilot that no
robot carries (in the hangar or the storage), into choiceValue
=================
*/
static void Hangar_BuildStoreWeapons( void ) {
	int		index;

	hangarMenuInfo.numChoices = 0;
	for ( index = 0; index < uiAccount.numWeapons; index++ ) {
		if ( !UI_AccountWeaponCarrier( index, NULL, NULL ) ) {
			Hangar_AddChoice( CHOICE_OWN, index );
		}
	}
}


/*
=================
Hangar_WeaponFits

the weapon fits the selected slot of the selected robot (its class)
=================
*/
static qboolean Hangar_WeaponFits( int weapon ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();

	if ( !robot || weapon < 0 || weapon >= uiAccount.numWeapons
		|| hangarMenuInfo.selectedSlot >= bg_robots[robot->type].numSlots ) {
		return qfalse;
	}
	return bg_robotWeapons[uiAccount.weapons[weapon].type].weaponClass
		== bg_robots[robot->type].slotClass[hangarMenuInfo.selectedSlot];
}


/*
=================
Hangar_UpdateStrip

the cards of the open list: the weapons for the selected slot, the storage robots
or the robot types of the shop
=================
*/
static void Hangar_UpdateStrip( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	int				index;

	int				total = 0;

	hangarMenuInfo.numCards = 0;
	if ( hangarMenuInfo.strip == STRIP_WEAPONS && !robot ) {
		hangarMenuInfo.strip = STRIP_NONE;
	}
	// another list or storage section, for the weapon list another bay or slot: from the first page
	index = hangarMenuInfo.strip * 2 + Hangar_Section();
	if ( hangarMenuInfo.strip == STRIP_WEAPONS ) {
		index += ( hangarMenuInfo.selected * ROBOT_MAX_SLOTS + hangarMenuInfo.selectedSlot + 1 ) * 16;
	}
	if ( index != hangarMenuInfo.stripKey ) {
		hangarMenuInfo.stripKey = index;
		hangarMenuInfo.stripOffset = 0;
	}
	// WALKER 03.12.2026: every list by pages of MAX_CARDS (the storage has no limit)
	switch ( hangarMenuInfo.strip ) {
	case STRIP_WEAPONS:
		Hangar_BuildChoices();
		total = hangarMenuInfo.numChoices;
		break;
	case STRIP_STORAGE:
		if ( hangarMenuInfo.storageSection == SECTION_WEAPONS ) {
			Hangar_BuildStoreWeapons();
			total = hangarMenuInfo.numChoices;
		} else {
			total = uiAccount.numStored;
		}
		break;
	case STRIP_SHOP:
		total = hangarMenuInfo.shopSection == SECTION_WEAPONS ? RWEAPON_COUNT : ROBOT_COUNT;
		break;
	}
	Hangar_LayoutStrip();
	if ( hangarMenuInfo.stripOffset > total - 1 ) {
		hangarMenuInfo.stripOffset = ( total - 1 ) / MAX_CARDS * MAX_CARDS;
	}
	if ( hangarMenuInfo.stripOffset < 0 ) {
		hangarMenuInfo.stripOffset = 0;
	}
	hangarMenuInfo.numCards = total - hangarMenuInfo.stripOffset;
	if ( hangarMenuInfo.numCards > MAX_CARDS ) {
		hangarMenuInfo.numCards = MAX_CARDS;
	}
	if ( hangarMenuInfo.numCards < 0 ) {
		hangarMenuInfo.numCards = 0;
	}
	for ( index = 0; index < MAX_CARDS; index++ ) {
		hangarButton_t	*card = &hangarMenuInfo.cards[index];
		int				choice = hangarMenuInfo.stripOffset + index;

		if ( index >= hangarMenuInfo.numCards ) {
			Hangar_Show( card, qfalse );
			continue;
		}
		Hangar_SetButton( card, "", "", qtrue );
		if ( hangarMenuInfo.strip == STRIP_WEAPONS && hangarMenuInfo.choiceKind[choice] == CHOICE_BUY ) {
			card->enabled = uiAccount.currency >= Hangar_WeaponPrice( hangarMenuInfo.choiceValue[choice] );
		} else if ( hangarMenuInfo.strip == STRIP_STORAGE && hangarMenuInfo.storageSection == SECTION_WEAPONS ) {
			card->enabled = Hangar_WeaponFits( hangarMenuInfo.choiceValue[choice] );
		} else if ( hangarMenuInfo.strip == STRIP_SHOP && hangarMenuInfo.shopSection == SECTION_WEAPONS ) {
			card->enabled = uiAccount.currency >= Hangar_WeaponPrice( choice ) && uiAccount.numWeapons < MAX_ACCOUNT_WEAPONS;
		} else if ( hangarMenuInfo.strip == STRIP_SHOP ) {
			card->enabled = uiAccount.currency >= Hangar_RobotPrice( choice )
				&& ( uiAccount.numRobots < ROBOT_HANGAR_SIZE || uiAccount.numStored < ROBOT_STORAGE_SIZE );
		}
	}
	if ( hangarMenuInfo.strip != STRIP_NONE ) {
		Hangar_SetButton( &hangarMenuInfo.stripClose, "X", "", qtrue );
	} else {
		Hangar_Show( &hangarMenuInfo.stripClose, qfalse );
	}
	if ( total > MAX_CARDS ) {
		Hangar_SetButton( &hangarMenuInfo.stripPrev, "<", "", hangarMenuInfo.stripOffset > 0 );
		Hangar_SetButton( &hangarMenuInfo.stripNext, ">", "", hangarMenuInfo.stripOffset + MAX_CARDS < total );
	} else {
		Hangar_Show( &hangarMenuInfo.stripPrev, qfalse );
		Hangar_Show( &hangarMenuInfo.stripNext, qfalse );
	}
	if ( hangarMenuInfo.strip == STRIP_STORAGE || hangarMenuInfo.strip == STRIP_SHOP ) {
		Hangar_SetButton( &hangarMenuInfo.storageRobots, "ROBOTS", "", qtrue );
		hangarMenuInfo.storageRobots.marked = Hangar_Section() == SECTION_ROBOTS;
		Hangar_SetButton( &hangarMenuInfo.storageWeapons, "WEAPONS", "", qtrue );
		hangarMenuInfo.storageWeapons.marked = Hangar_Section() == SECTION_WEAPONS;
	} else {
		Hangar_Show( &hangarMenuInfo.storageRobots, qfalse );
		Hangar_Show( &hangarMenuInfo.storageWeapons, qfalse );
	}
}

/*
=================
Hangar_StripTotal

the number of entries of the open list (the pages)
=================
*/
static int Hangar_StripTotal( void ) {
	switch ( hangarMenuInfo.strip ) {
	case STRIP_WEAPONS:
		return hangarMenuInfo.numChoices;
	case STRIP_STORAGE:
		return hangarMenuInfo.storageSection == SECTION_WEAPONS ? hangarMenuInfo.numChoices : uiAccount.numStored;
	case STRIP_SHOP:
		return hangarMenuInfo.shopSection == SECTION_WEAPONS ? RWEAPON_COUNT : ROBOT_COUNT;
	}
	return 0;
}


/*
=================
Hangar_PaintExists, Hangar_NextPaint

WALKER (01.12.2026): the paints a robot has (its skin files), the next one after the
current, round; -1 when the robot has only one paint
=================
*/
static qboolean Hangar_PaintExists( int type, int paint ) {
	// once per robot and paint: the file system prints every miss, and the buttons are
	// updated every frame
	static int		known[ROBOT_COUNT][ROBOT_PAINTS];		// 0 not checked, 1 has, 2 has not
	fileHandle_t	file;
	int				length;

	if ( !known[type][paint] ) {
		length = trap_FS_FOpenFile( va( "models/players/%s/lower_%s.skin", bg_robots[type].model,
			bg_robotPaints[paint] ), &file, FS_READ );
		if ( length >= 0 && file ) {
			trap_FS_FCloseFile( file );
		}
		known[type][paint] = length > 0 ? 1 : 2;
	}
	return known[type][paint] == 1;
}

static int Hangar_NextPaint( int type, int paint ) {
	int		step;

	for ( step = 1; step < ROBOT_PAINTS; step++ ) {
		int		next = ( paint + step ) % ROBOT_PAINTS;
		if ( Hangar_PaintExists( type, next ) ) {
			return next;
		}
	}
	return -1;
}

static void Hangar_ChangePaint( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	int				next;

	if ( !robot ) {
		return;
	}
	next = Hangar_NextPaint( robot->type, robot->paint );
	if ( next < 0 || next == robot->paint ) {
		return;
	}
	if ( UI_OnlineHangar( "paint", va( "\"bay\":%i,\"paint\":%i", hangarMenuInfo.selected, next ), hangarMenuInfo.message, sizeof( hangarMenuInfo.message ) ) ) {
		return;
	}
	robot->paint = next;
	UI_AccountSave();
	UI_AccountUpdate();		// walker_robots with the new paint
}


/*
=================
Hangar_UpdateButtons
=================
*/
static void Hangar_UpdateButtons( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	accountWeapon_t	*weapon;
	int				now = UI_AccountTime();
	int				index, numSlots, actionsY;

	Hangar_SetButton( &hangarMenuInfo.autoRotate,
		trap_Cvar_VariableValue( "ui_hangarAutoRotate" ) ? "ROTATE: ON" : "ROTATE: OFF", "", qtrue );
	Hangar_SetButton( &hangarMenuInfo.light,
		trap_Cvar_VariableValue( "ui_hangarLight" ) ? "LIGHT: ON" : "LIGHT: OFF", "", qtrue );
	Hangar_SetButton( &hangarMenuInfo.weaponsShown,
		trap_Cvar_VariableValue( "ui_hangarNoWeapons" ) ? "WEAPONS: OFF" : "WEAPONS: ON", "", !hangarMenuInfo.weaponView );
	Hangar_SetButton( &hangarMenuInfo.viewWeapon, hangarMenuInfo.weaponView ? "VIEW ROBOT" : "VIEW WEAPON", "", qtrue );
	if ( robot ) {
		int		paint = robot->paint > 0 && robot->paint < ROBOT_PAINTS ? robot->paint : 0;
		Hangar_SetButton( &hangarMenuInfo.paint, va( "PAINT: %s", bg_robotPaintTitles[paint] ), "",
			!hangarMenuInfo.weaponView && Hangar_NextPaint( robot->type, paint ) >= 0 );
	} else {
		Hangar_SetButton( &hangarMenuInfo.paint, "PAINT", "", qfalse );
	}
	Hangar_SetButton( &hangarMenuInfo.storage, "STORAGE", "", qtrue );		// 03.12.2026: no limit - no count
	hangarMenuInfo.storage.style = STYLE_STORAGE;
	hangarMenuInfo.storage.marked = hangarMenuInfo.strip == STRIP_STORAGE;
	Hangar_SetButton( &hangarMenuInfo.shop, "SHOP", "", qtrue );
	hangarMenuInfo.shop.style = STYLE_SHOP;
	hangarMenuInfo.shop.marked = hangarMenuInfo.strip == STRIP_SHOP;

	numSlots = bg_robots[robot ? robot->type : hangarMenuInfo.shopType].numSlots;
	actionsY = Hangar_ActionsY( numSlots );
	for ( index = 0; index < ROBOT_MAX_SLOTS; index++ ) {
		Hangar_Show( &hangarMenuInfo.slots[index], qfalse );
	}
	Hangar_Show( &hangarMenuInfo.upgradeRobot, qfalse );
	Hangar_Show( &hangarMenuInfo.upgradeWeapon, qfalse );
	Hangar_Show( &hangarMenuInfo.changeWeapon, qfalse );
	Hangar_Show( &hangarMenuInfo.buy, qfalse );
	Hangar_Show( &hangarMenuInfo.sellRobot, qfalse );
	Hangar_Show( &hangarMenuInfo.changeRobot, qfalse );
	Hangar_Show( &hangarMenuInfo.sellWeapon, qfalse );
	Hangar_Show( &hangarMenuInfo.shopPrev, qfalse );
	Hangar_Show( &hangarMenuInfo.shopNext, qfalse );
	if ( hangarMenuInfo.selectedSlot >= numSlots ) {
		hangarMenuInfo.selectedSlot = 0;
	}
	Hangar_UpdateStrip();

	if ( !robot ) {
		// an empty bay: the robot shown is bought here, it comes with the weapons drawn on it
		const robotInfo_t	*info = &bg_robots[hangarMenuInfo.shopType];
		int					price = Hangar_RobotPrice( hangarMenuInfo.shopType );

		Hangar_SetButton( &hangarMenuInfo.buy, price ? "BUY" : "TAKE", price ? va( "%s CR", Hangar_Number( price ) ) : "FREE",
			uiAccount.currency >= price );
		Hangar_SetButton( &hangarMenuInfo.shopPrev, "<", "", qtrue );
		Hangar_SetButton( &hangarMenuInfo.shopNext, ">", "", qtrue );
		Hangar_PlaceButton( &hangarMenuInfo.shopPrev, ROBOT_BUTTON_Y );
		Hangar_PlaceButton( &hangarMenuInfo.buy, ROBOT_BUTTON_Y );
		Hangar_PlaceButton( &hangarMenuInfo.shopNext, ROBOT_BUTTON_Y );
		// 03.12.2026: or a robot of the storage into this bay
		Hangar_SetButton( &hangarMenuInfo.changeRobot, "FROM STORAGE", "", uiAccount.numStored > 0 );
		hangarMenuInfo.changeRobot.marked = hangarMenuInfo.strip == STRIP_STORAGE && hangarMenuInfo.storageSection == SECTION_ROBOTS;
		hangarMenuInfo.changeRobot.item.width = PANEL_W - 2 * PANEL_PAD;
		hangarMenuInfo.changeRobot.item.generic.right = hangarMenuInfo.changeRobot.item.generic.x + hangarMenuInfo.changeRobot.item.width;
		for ( index = 0; index < numSlots; index++ ) {
			int		type = info->defaultWeapon[index];
			hangarMenuInfo.slots[index].enabled = qtrue;
			Hangar_PlaceSlot( index, numSlots, bg_weaponClassNames[info->slotClass[index]], bg_robotWeapons[type].title, 1, "" );
			hangarMenuInfo.slots[index].avatar = type + 1;
			hangarMenuInfo.slots[index].marked = ( index == hangarMenuInfo.selectedSlot );
		}
		return;
	}

	// the robot panel: upgrade the robot or finish its upgrade
	if ( robot->upgrading ) {
		int		cost = BG_SpeedUpCost( robot->upgradeEnd - now );
		Hangar_SetButton( &hangarMenuInfo.upgradeRobot, va( "FINISH %s", Hangar_DurationShort( robot->upgradeEnd - now ) ),
			va( "%i CR", cost ), uiAccount.currency >= cost );
	} else if ( robot->level < ROBOT_LEVELS ) {
		int		cost = BG_RobotUpgradeCost( robot->level );
		Hangar_SetButton( &hangarMenuInfo.upgradeRobot, "UPGRADE",
			va( "%i PTS %s", cost, Hangar_DurationShort( BG_UpgradeTime( robot->level ) ) ), uiAccount.points >= cost );
	}
	Hangar_PlaceButton( &hangarMenuInfo.upgradeRobot, ROBOT_BUTTON_Y );
	// 03.12.2026: CHANGE (a robot of the storage takes the bay) and SELL under UPGRADE, as the
	// weapons have; the price of the sale is in its confirmation
	Hangar_SetButton( &hangarMenuInfo.changeRobot, "CHANGE", "", uiAccount.numStored > 0 );
	hangarMenuInfo.changeRobot.marked = hangarMenuInfo.strip == STRIP_STORAGE && hangarMenuInfo.storageSection == SECTION_ROBOTS;
	hangarMenuInfo.changeRobot.item.width = PANEL_W - 2 * PANEL_PAD - SELL_W - 3;
	hangarMenuInfo.changeRobot.item.generic.right = hangarMenuInfo.changeRobot.item.generic.x + hangarMenuInfo.changeRobot.item.width;
	Hangar_SetButton( &hangarMenuInfo.sellRobot, UI_AccountFree() ? "REMOVE" : "SELL", "", uiAccount.numRobots > 1 && !robot->upgrading );

	// the slots: the weapon avatar, its class (LIGHT, MEDIUM, HEAVY - written whole since
	// 02.12.2026), name and level
	for ( index = 0; index < numSlots; index++ ) {
		accountWeapon_t	*slotWeapon = Hangar_SlotWeapon( index );
		const char		*className = bg_weaponClassNames[bg_robots[robot->type].slotClass[index]];
		if ( slotWeapon ) {
			hangarMenuInfo.slots[index].enabled = qtrue;
			Hangar_PlaceSlot( index, numSlots, className, bg_robotWeapons[slotWeapon->type].title, slotWeapon->level,
				slotWeapon->upgrading ? ( Hangar_SlotGrid( numSlots ) ? "UPGRADING"
				: va( "UPGRADING %s", Hangar_Duration( slotWeapon->upgradeEnd - now ) ) ) : "" );
			hangarMenuInfo.slots[index].avatar = slotWeapon->type + 1;
		} else {
			hangarMenuInfo.slots[index].enabled = qfalse;
			Hangar_PlaceSlot( index, numSlots, className, "EMPTY", 0, Hangar_SlotGrid( numSlots ) ? "" : "no weapon" );
		}
		hangarMenuInfo.slots[index].marked = ( index == hangarMenuInfo.selectedSlot );
	}

	// the weapon actions: upgrade the weapon of the selected slot, change it
	weapon = Hangar_SlotWeapon( hangarMenuInfo.selectedSlot );
	if ( weapon && weapon->upgrading ) {
		int		cost = BG_SpeedUpCost( weapon->upgradeEnd - now );
		Hangar_SetButton( &hangarMenuInfo.upgradeWeapon, va( "FINISH  %s", Hangar_Duration( weapon->upgradeEnd - now ) ),
			va( "%i CR", cost ), uiAccount.currency >= cost );
	} else if ( weapon && weapon->level < WEAPON_LEVELS ) {
		int		cost = BG_WeaponUpgradeCost( weapon->type, weapon->level );
		Hangar_SetButton( &hangarMenuInfo.upgradeWeapon, "UPGRADE",
			va( "%i PTS  %s", cost, Hangar_Duration( BG_UpgradeTime( weapon->level ) ) ), uiAccount.points >= cost );
	}
	Hangar_SetButton( &hangarMenuInfo.changeWeapon, weapon ? "CHANGE" : "PUT A WEAPON", "", qtrue );
	hangarMenuInfo.changeWeapon.marked = hangarMenuInfo.strip == STRIP_WEAPONS;
	Hangar_PlaceButton( &hangarMenuInfo.upgradeWeapon, actionsY );
	Hangar_PlaceButton( &hangarMenuInfo.changeWeapon, actionsY + BUTTON2_H + 3 );
	if ( weapon ) {
		Hangar_SetButton( &hangarMenuInfo.sellWeapon, UI_AccountFree() ? "REMOVE" : "SELL", "", !weapon->upgrading );
		Hangar_PlaceButton( &hangarMenuInfo.sellWeapon, actionsY + BUTTON2_H + 3 );
	}
	// WALKER 04.12.2026: a local pilot has no upgrades: CHANGE and REMOVE take their place
	if ( UI_AccountFree() ) {
		Hangar_Show( &hangarMenuInfo.upgradeRobot, qfalse );
		Hangar_Show( &hangarMenuInfo.upgradeWeapon, qfalse );
		Hangar_PlaceButton( &hangarMenuInfo.changeWeapon, actionsY );
		if ( weapon ) {
			Hangar_PlaceButton( &hangarMenuInfo.sellWeapon, actionsY );
		}
	}
}

/*
=================
Hangar_Text
=================
*/
static void Hangar_Text( int x, int y, const char *text, int align, float *color ) {
	UI_DrawString( x, y, text, align | UI_THINFONT, color );		// WALKER 30.11.2026: the thin 5x10 font
}

// the top bar and the panel titles: the 6x12 font
static void Hangar_TextTiny( int x, int y, const char *text, int align, float *color ) {
	UI_DrawString( x, y, text, align | UI_TINYFONT, color );
}


/*
=================
Hangar_Rule

thin separator line across the panel
=================
*/
static void Hangar_Rule( int y ) {
	UI_FillRect( PANEL_X + PANEL_PAD, y, PANEL_W - 2 * PANEL_PAD, 1, hangarRuleColor );
}


/*
=================
Hangar_DrawLine

a characteristic: name on the left, value and the gain of the next level on the right
=================
*/
static void Hangar_DrawLine( int y, const char *name, const char *value, const char *next ) {
	Hangar_Text( PANEL_X + PANEL_PAD, y, name, UI_LEFT, hangarDimColor );
	Hangar_Text( VALUE_X, y, value, UI_RIGHT, hangarTextColor );
	if ( next && next[0] ) {
		Hangar_Text( PANEL_X + PANEL_W - PANEL_PAD, y, next, UI_RIGHT, hangarGreenColor );
	}
}


/*
=================
Hangar_WrapText

text in lines of at most maxChars, broken at spaces; returns the number of lines drawn
=================
*/
static int Hangar_WrapText( int x, int y, const char *text, int maxChars, int maxLines, float *color ) {
	char	line[64];
	int		lines = 0;

	if ( maxChars >= (int)sizeof( line ) ) {
		maxChars = sizeof( line ) - 1;
	}
	while ( *text && lines < maxLines ) {
		int		length = strlen( text ), cut = length;

		if ( length > maxChars ) {
			for ( cut = maxChars; cut > 0 && text[cut] != ' '; cut-- ) {
			}
			if ( cut == 0 ) {
				cut = maxChars;
			}
		}
		Q_strncpyz( line, text, cut + 1 );
		Hangar_Text( x, y + lines * THINFONT_HEIGHT, line, UI_LEFT, color );
		lines++;
		text += cut;
		while ( *text == ' ' ) {
			text++;
		}
	}
	return lines;
}

/*
=================
Hangar_DrawWeaponLines

damage per shot, rate, range, magazine and reload of a weapon at its level, with the
gain of the next one (the level gives damage only)
=================
*/
static void Hangar_DrawWeaponLines( int y, int type, int level, qboolean showNext ) {
	int		next = level < WEAPON_LEVELS ? level + 1 : level;
	int		value;

	showNext = showNext && next > level;
	value = BG_WeaponDamage( type, level );
	Hangar_DrawLine( y, "DMG", Hangar_Number( value ),
		showNext ? va( "+%s", Hangar_Number( BG_WeaponDamage( type, next ) - value ) ) : "" );
	y += LINE;
	value = BG_WeaponInterval( type, level );
	Hangar_DrawLine( y, "RATE", va( "%i.%i/s", 1000 / value, ( 10000 / value ) % 10 ),
		showNext ? va( "%i.%i/s", 1000 / BG_WeaponInterval( type, next ), ( 10000 / BG_WeaponInterval( type, next ) ) % 10 ) : "" );
	y += LINE;
	Hangar_DrawLine( y, "RANGE", va( "%i m", bg_robotWeapons[type].range ), "" );
	y += LINE;
	Hangar_DrawLine( y, "AMMO", va( "%i", bg_robotWeapons[type].clip ), "" );
	y += LINE;
	value = bg_robotWeapons[type].reload;
	Hangar_DrawLine( y, "RELOAD", va( "%i.%i s", value / 1000, ( value / 100 ) % 10 ), "" );
}


/*
=================
Hangar_PanelFrame

a panel on the right: dark box, accent line on top, a title in the 6x12 font
=================
*/
static void Hangar_PanelFrame( int y, int height, const char *title ) {
	UI_FillRect( PANEL_X, y, PANEL_W, height, hangarPanelColor );
	UI_FillRect( PANEL_X, y, PANEL_W, 2, hangarAccentColor );
	Hangar_TextTiny( PANEL_X + PANEL_PAD, y + 6, title, UI_LEFT, hangarAccentColor );
}


/*
=================
Hangar_DrawPanel

WALKER 30.11.2026: the narrow column on the right. The robot: name, level, description,
characteristics with the gain of the next level, the upgrade (or the shop buttons). The
weapons: the slots with weapon avatars, the weapon of the selected slot, its upgrade and
change (the buttons are menu items placed by Hangar_UpdateButtons)
=================
*/
static void Hangar_DrawPanel( void ) {
	accountRobot_t		*robot = Hangar_SelectedRobot();
	const robotInfo_t	*info;
	accountWeapon_t		*weapon;
	int					type, level, y, next, value;
	qboolean			showNext;

	if ( robot ) {
		type = robot->type;
		level = robot->level;
	} else {
		type = hangarMenuInfo.shopType;
		level = 1;
	}
	info = &bg_robots[type];
	showNext = robot && !robot->upgrading && !UI_AccountFree();		// WALKER 04.12.2026: no upgrades locally

	// the robot (03.12.2026: the panel title ROBOTS, as the weapon panel has WEAPONS; the
	// name and the level under it)
	Hangar_PanelFrame( ROBOT_PANEL_Y, ROBOT_PANEL_H, "ROBOTS" );
	Hangar_TextTiny( PANEL_X + PANEL_PAD, ROBOT_NAME_Y, info->title, UI_LEFT, hangarTextColor );
	Hangar_Text( PANEL_X + PANEL_W - PANEL_PAD, ROBOT_NAME_Y + 1, robot ? va( "LV %i/%i", level, ROBOT_LEVELS ) : "SHOP",
		UI_RIGHT, hangarAccentColor );
	Hangar_WrapText( PANEL_X + PANEL_PAD, ROBOT_NAME_Y + 14, info->description, ( PANEL_W - 2 * PANEL_PAD ) / THINFONT_WIDTH, 2, hangarDimColor );
	y = ROBOT_NAME_Y + 38;
	Hangar_Rule( y - 3 );

	next = level < ROBOT_LEVELS ? level + 1 : level;
	value = BG_RobotStructure( type, level );
	Hangar_DrawLine( y, "STRUCT", Hangar_Number( value ),
		showNext && next > level ? va( "+%s", Hangar_Number( BG_RobotStructure( type, next ) - value ) ) : "" );
	y += LINE;
	value = BG_RobotArmor( type, level );
	Hangar_DrawLine( y, "ARMOR", value ? va( "%i", value ) : "-",
		showNext && next > level && value ? va( "+%i", BG_RobotArmor( type, next ) - value ) : "" );
	y += LINE;
	value = BG_RobotShield( type, level );
	Hangar_DrawLine( y, "SHIELD", value ? Hangar_Number( value ) : "-",
		showNext && next > level && value ? va( "+%s", Hangar_Number( BG_RobotShield( type, next ) - value ) ) : "" );
	y += LINE;
	value = BG_RobotSpeed( type, level );
	Hangar_DrawLine( y, "SPEED", va( "%ikm/h", value ),
		showNext && next > level && BG_RobotSpeed( type, next ) > value ? va( "+%i", BG_RobotSpeed( type, next ) - value ) : "" );
	if ( robot && !robot->upgrading && robot->level >= ROBOT_LEVELS && !UI_AccountFree() ) {
		Hangar_Text( PANEL_X + PANEL_W / 2, ROBOT_BUTTON_Y + 7, "THE LAST LEVEL", UI_CENTER, hangarDimColor );
	}

	// the weapons
	Hangar_PanelFrame( WEAPON_PANEL_Y, WEAPON_PANEL_H, "WEAPONS" );
	y = Hangar_DetailsY( info->numSlots );
	if ( !robot ) {
		Hangar_Text( PANEL_X + PANEL_W - PANEL_PAD, WEAPON_PANEL_Y + 8, "COMES WITH", UI_RIGHT, hangarDimColor );
		Hangar_WrapText( PANEL_X + PANEL_PAD, y, "Empty bay: take a robot here or in the SHOP.",
			( PANEL_W - 2 * PANEL_PAD ) / THINFONT_WIDTH, 3, hangarDimColor );
		return;
	}
	Hangar_Rule( y - 3 );
	weapon = Hangar_SlotWeapon( hangarMenuInfo.selectedSlot );
	if ( weapon ) {
		Hangar_DrawWeaponLines( y, weapon->type, weapon->level, !weapon->upgrading && !UI_AccountFree() );
		if ( !weapon->upgrading && weapon->level >= WEAPON_LEVELS && !UI_AccountFree() ) {
			Hangar_Text( PANEL_X + PANEL_W / 2, Hangar_ActionsY( info->numSlots ) + 7, "THE LAST LEVEL", UI_CENTER, hangarDimColor );
		}
	} else {
		Hangar_WrapText( PANEL_X + PANEL_PAD, y, "Empty slot: put a weapon in it.", ( PANEL_W - 2 * PANEL_PAD ) / THINFONT_WIDTH, 2, hangarDimColor );
	}
}

/*
=================
Hangar_DrawAvatar

WALKER 30.11.2026: a weapon in a small dark window (3/4 view, a lamp over the camera)
=================
*/
static void Hangar_DrawAvatar( int x, int y, int width, int height, int type ) {
	static vec3_t	avatarAngles = { 12, 118, 0 };

	UI_FillRect( x, y, width, height, hangarBarColor );
	if ( type >= 0 && type < RWEAPON_COUNT ) {
		UI_DrawRobotWeapon( x, y, width, height, hangarMenuInfo.weaponModels[type], UI_RobotWeaponBarrel( type ),
			avatarAngles, 1.35f, 0 );
	}
}


/*
=================
Hangar_DrawButton
=================
*/
static void Hangar_DrawButton( void *self ) {
	hangarButton_t	*button = (hangarButton_t *)self;
	menucommon_s	*item = &button->item.generic;
	qboolean		focus = ( item->parent->cursor == item->menuPosition );
	qboolean		narrow = button->item.width < 160;
	float			*color, *fill, *border;
	int				width = button->item.width, height = button->item.height;
	int				textY = item->y + ( height - THINFONT_HEIGHT ) / 2;

	if ( button->style != STYLE_PLAIN ) {
		// WALKER 30.11.2026: STORAGE (blue) and SHOP (dark red), white letters
		if ( button->style == STYLE_STORAGE ) {
			fill = focus || button->marked ? hangarStorageFocusColor : hangarStorageColor;
		} else {
			fill = focus || button->marked ? hangarShopFocusColor : hangarShopColor;
		}
		UI_FillRect( item->x, item->y, width, height, fill );
		UI_DrawRect( item->x, item->y, width, height, focus || button->marked ? colorWhite : hangarBorderColor );
		Hangar_TextTiny( item->x + width / 2, item->y + ( height - TINYFONT_HEIGHT ) / 2, button->label, UI_CENTER, colorWhite );
		return;
	}
	if ( focus ) {
		fill = hangarButtonFocusColor;
	} else {
		fill = button->marked ? hangarButtonMarkedColor : hangarButtonColor;
	}
	border = ( focus || button->marked ) ? hangarAccentColor : hangarBorderColor;
	UI_FillRect( item->x, item->y, width, height, fill );
	UI_DrawRect( item->x, item->y, width, height, border );
	if ( !button->enabled ) {
		color = hangarDimColor;
	} else {
		color = focus ? colorWhite : hangarAccentColor;
	}
	if ( button->corner[0] && !button->avatar ) {
		// 04.12.2026: an empty slot of the grid
		UI_DrawString( item->x + 3, item->y + 3, button->corner, UI_LEFT | UI_MICROFONT, hangarDimColor );
		Hangar_Text( item->x + width / 2, item->y + height - 12, button->label, UI_CENTER, color );
	} else if ( button->avatar > 0 && button->avatar <= RWEAPON_COUNT ) {
		int		type = button->avatar - 1;

		if ( button->corner[0] ) {
			// 04.12.2026: a slot of the grid - the class in the corner, an upgrade in the other
			Hangar_DrawAvatar( item->x + 2, item->y + 2, width - 4, height - 15, type );
			UI_DrawString( item->x + 3, item->y + 3, button->corner, UI_LEFT | UI_MICROFONT, hangarDimColor );
			if ( button->detail[0] ) {
				UI_DrawString( item->x + width - 3, item->y + 3, "UPG", UI_RIGHT | UI_MICROFONT, color_yellow );
			}
			Hangar_Text( item->x + 4, item->y + height - 12, button->label, UI_LEFT, color );
		} else if ( narrow ) {
			// the avatar across the button, the label under it, the detail over it
			Hangar_DrawAvatar( item->x + 2, item->y + 2, width - 4, height - 15, type );
			Hangar_Text( item->x + 4, item->y + height - 12, button->label, UI_LEFT, color );
			if ( button->detail[0] ) {
				Hangar_Text( item->x + 4, item->y + 4, button->detail, UI_LEFT, color_yellow );
			}
		} else {
			int		avatarW = height * 8 / 5;

			Hangar_DrawAvatar( item->x + 2, item->y + 2, avatarW, height - 4, type );
			Hangar_Text( item->x + avatarW + 8, textY, button->label, UI_LEFT, color );
			Hangar_Text( item->x + width - 6, textY, button->detail, UI_RIGHT, button->enabled ? hangarTextColor : hangarDimColor );
		}
	} else if ( button->detail[0] && narrow && height >= 2 * THINFONT_HEIGHT + 2 ) {
		// the label, the detail under it
		Hangar_Text( item->x + 5, item->y + 2, button->label, UI_LEFT, color );
		Hangar_Text( item->x + 5, item->y + height - THINFONT_HEIGHT - 2, button->detail, UI_LEFT,
			button->enabled ? hangarTextColor : hangarDimColor );
	} else if ( button->detail[0] ) {
		Hangar_Text( item->x + 5, textY, button->label, UI_LEFT, color );
		Hangar_Text( item->x + width - 5, textY, button->detail, UI_RIGHT, button->enabled ? hangarTextColor : hangarDimColor );
	} else {
		Hangar_Text( item->x + width / 2, textY, button->label, UI_CENTER, color );
	}
}


/*
=================
Hangar_DrawStripFrame

the background of the open card list with its title (an inactive menu item drawn
after the preview and before the cards)
=================
*/
static void Hangar_DrawStripFrame( void *self ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	float			*accent;
	const char		*title, *hint = "";

	switch ( hangarMenuInfo.strip ) {
	case STRIP_WEAPONS:
		if ( !robot ) {
			return;
		}
		accent = hangarAccentColor;
		title = va( "%s WEAPONS FOR SLOT %i", bg_weaponClassNames[bg_robots[robot->type].slotClass[hangarMenuInfo.selectedSlot]],
			hangarMenuInfo.selectedSlot + 1 );
		break;
	case STRIP_STORAGE:
		// 03.12.2026: no count (no limit); the sections ROBOTS and WEAPONS are buttons after the title
		accent = hangarStorageFocusColor;
		title = "STORAGE";
		if ( hangarMenuInfo.storageSection == SECTION_WEAPONS ) {
			hint = robot ? va( "a weapon goes into slot %i", hangarMenuInfo.selectedSlot + 1 ) : "choose a robot first";
		} else {
			hint = robot ? va( "a robot changes places with bay %i", hangarMenuInfo.selected + 1 )
				: va( "a robot goes into bay %i", hangarMenuInfo.selected + 1 );
		}
		break;
	case STRIP_SHOP:
		accent = hangarShopFocusColor;
		title = "SHOP";
		if ( hangarMenuInfo.shopSection == SECTION_WEAPONS ) {
			hint = "a weapon goes to the storage";
		} else {
			hint = trap_Cvar_VariableValue( "ui_shopFree" ) ? "free for now; into the hangar, then the storage"
				: "into the hangar, then the storage";
		}
		break;
	default:
		return;
	}
	UI_FillRect( STRIP_X, STRIP_Y, STRIP_W, STRIP_H, hangarStripColor );
	UI_FillRect( STRIP_X, STRIP_Y, STRIP_W, 2, accent );
	Hangar_TextTiny( STRIP_X + 6, STRIP_Y + 4, title, UI_LEFT, colorWhite );
	if ( Hangar_StripTotal() > MAX_CARDS ) {
		// the page before the hint
		int		total = Hangar_StripTotal();
		const char	*page = va( "page %i / %i", hangarMenuInfo.stripOffset / MAX_CARDS + 1, ( total + MAX_CARDS - 1 ) / MAX_CARDS );

		Hangar_Text( STRIP_X + STRIP_W - 64, STRIP_Y + 5, page, UI_RIGHT, hangarDimColor );
		Hangar_Text( STRIP_X + STRIP_W - 64 - ( strlen( page ) + 2 ) * THINFONT_WIDTH, STRIP_Y + 5, hint, UI_RIGHT, hangarDimColor );
	} else {
		Hangar_Text( STRIP_X + STRIP_W - 26, STRIP_Y + 5, hint, UI_RIGHT, hangarDimColor );
	}
	if ( hangarMenuInfo.strip == STRIP_STORAGE && !Hangar_StripTotal() ) {
		Hangar_Text( STRIP_X + STRIP_W / 2, CARDS_Y + CARD_HEIGHT / 2 - 5, hangarMenuInfo.storageSection == SECTION_WEAPONS
			? "NO FREE WEAPONS: A WEAPON TAKEN OUT OF A SLOT OR BOUGHT COMES HERE"
			: "NO ROBOTS: THEY COME HERE FROM THE SHOP WHEN THE HANGAR IS FULL", UI_CENTER, hangarDimColor );
	}
}


/*
=================
Hangar_DrawCard

a card of the open list: a weapon (avatar, name, where it is or its price) or a robot
(model, name and level, what a click does)
=================
*/
static void Hangar_DrawCard( void *self ) {
	hangarButton_t	*button = (hangarButton_t *)self;
	menucommon_s	*item = &button->item.generic;
	qboolean		focus = ( item->parent->cursor == item->menuPosition );
	int				index = item->id - ID_CARD0;
	int				x = item->x, y = item->y, width = button->item.width, height = button->item.height;
	int				centre = x + width / 2;
	float			*nameColor = button->enabled ? ( focus ? colorWhite : hangarAccentColor ) : hangarDimColor;
	const char		*name = "", *info = "";
	float			*infoColor = hangarTextColor;

	UI_FillRect( x, y, width, height, focus ? hangarButtonFocusColor : hangarButtonColor );
	UI_DrawRect( x, y, width, height, focus ? hangarAccentColor : hangarBorderColor );
	if ( hangarMenuInfo.strip == STRIP_WEAPONS ) {
		int		choice = hangarMenuInfo.stripOffset + index;
		int		kind = hangarMenuInfo.choiceKind[choice], value = hangarMenuInfo.choiceValue[choice];

		if ( kind == CHOICE_OWN ) {
			accountRobot_t	*carrier;
			int				slot, storedIndex;

			Hangar_DrawAvatar( x + 2, y + 2, width - 4, 48, uiAccount.weapons[value].type );
			name = va( "%s LV %i", bg_robotWeapons[uiAccount.weapons[value].type].title, uiAccount.weapons[value].level );
			carrier = UI_AccountWeaponCarrier( value, &slot, &storedIndex );
			if ( !carrier ) {
				info = "in store";
			} else if ( storedIndex >= 0 ) {
				info = va( "%s storage", bg_robots[carrier->type].title );
			} else {
				info = va( "%s bay %i", bg_robots[carrier->type].title, (int)( carrier - uiAccount.robots ) + 1 );
			}
		} else if ( kind == CHOICE_BUY ) {
			Hangar_DrawAvatar( x + 2, y + 2, width - 4, 48, value );
			name = bg_robotWeapons[value].title;
			info = Hangar_WeaponPrice( value ) ? va( "BUY %s", Hangar_Number( Hangar_WeaponPrice( value ) ) ) : "TAKE";
			infoColor = button->enabled ? hangarMoneyColor : hangarDimColor;
		} else {
			UI_FillRect( x + 2, y + 2, width - 4, 48, hangarBarColor );
			Hangar_Text( centre, y + 21, "- - -", UI_CENTER, hangarDimColor );
			name = "TAKE OUT";
			info = "empty slot";
		}
	} else if ( hangarMenuInfo.strip == STRIP_STORAGE && hangarMenuInfo.storageSection == SECTION_WEAPONS ) {
		// 03.12.2026: a free weapon of the storage, a low card as in the shop: the name at the
		// left, the level at the right, the class in the corner (dim: not for the selected slot)
		int		weapon = hangarMenuInfo.choiceValue[hangarMenuInfo.stripOffset + index];
		int		type = uiAccount.weapons[weapon].type;

		Hangar_DrawAvatar( x + 2, y + 2, width - 4, 48, type );
		UI_DrawString( x + 4, y + 4, bg_weaponClassNames[bg_robotWeapons[type].weaponClass], UI_LEFT | UI_MICROFONT,
			button->enabled ? hangarTextColor : hangarDimColor );
		if ( uiAccount.weapons[weapon].upgrading ) {
			UI_DrawString( x + width - 4, y + 4, "UPGRADING", UI_RIGHT | UI_MICROFONT, color_yellow );
		}
		Hangar_Text( x + 4, y + height - 13, bg_robotWeapons[type].title, UI_LEFT, nameColor );
		Hangar_Text( x + width - 4, y + height - 13, va( "LV %i", uiAccount.weapons[weapon].level ), UI_RIGHT,
			button->enabled ? hangarTextColor : hangarDimColor );
		return;
	} else if ( hangarMenuInfo.strip == STRIP_STORAGE && hangarMenuInfo.stripOffset + index < uiAccount.numStored ) {
		// 03.12.2026: no "SWAP BAY" any more (the hint of the strip says it), a low card
		accountRobot_t	*robot = &uiAccount.stored[hangarMenuInfo.stripOffset + index];

		Hangar_FaceYaw( &hangarMenuInfo.storedPlayers[index], hangarMenuInfo.bayYaw + index * 25 );
		UI_DrawPlayer( x + 2, y + 2, width - 4, 48, &hangarMenuInfo.storedPlayers[index], uis.realtime / 2 );
		if ( robot->upgrading ) {
			UI_DrawString( centre, y + 4, "UPGRADING", UI_CENTER | UI_MICROFONT, color_yellow );
		}
		Hangar_Text( x + 4, y + height - 13, bg_robots[robot->type].title, UI_LEFT, nameColor );
		Hangar_Text( x + width - 4, y + height - 13, va( "LV %i", robot->level ), UI_RIGHT,
			robot->upgrading ? color_yellow : hangarTextColor );
		return;
	} else if ( hangarMenuInfo.strip == STRIP_SHOP ) {
		// 03.12.2026: the shop card is lower - the name at the left, the price at the right
		// of one line; the weapons with their class in the corner
		int		type = hangarMenuInfo.stripOffset + index;
		int		price;

		if ( hangarMenuInfo.shopSection == SECTION_WEAPONS ) {
			if ( type >= RWEAPON_COUNT ) {
				return;
			}
			Hangar_DrawAvatar( x + 2, y + 2, width - 4, 48, type );
			UI_DrawString( x + 4, y + 4, bg_weaponClassNames[bg_robotWeapons[type].weaponClass], UI_LEFT | UI_MICROFONT, hangarDimColor );
			name = bg_robotWeapons[type].title;
			price = Hangar_WeaponPrice( type );
		} else {
			if ( type >= ROBOT_COUNT ) {
				return;
			}
			Hangar_FaceYaw( &hangarMenuInfo.shopPlayers[type], hangarMenuInfo.bayYaw + index * 25 );
			UI_DrawPlayer( x + 2, y + 2, width - 4, 48, &hangarMenuInfo.shopPlayers[type], uis.realtime / 2 );
			name = bg_robots[type].title;
			price = Hangar_RobotPrice( type );
		}
		Hangar_Text( x + 4, y + height - 13, name, UI_LEFT, nameColor );
		Hangar_Text( x + width - 4, y + height - 13, price ? Hangar_Number( price ) : "FREE", UI_RIGHT,
			button->enabled ? hangarMoneyColor : hangarDimColor );
		return;
	}
	Hangar_Text( centre, y + height - 30, name, UI_CENTER, nameColor );
	Hangar_Text( centre, y + height - 17, info, UI_CENTER, infoColor );
}

/*
=================
Light controls

WALKER (28.11.2026): sliders for the key and ambient light (cvars ui_hangarKey 0..2,
ui_hangarAmbient 0..1, read by the renderer, tr_light.c) and the light direction dial
=================
*/
static float Hangar_SliderShare( int control ) {
	if ( control == LIGHT_KEY ) {
		return Com_Clamp( 0, 1, trap_Cvar_VariableValue( "ui_hangarKey" ) / 2 );
	}
	return Com_Clamp( 0, 1, trap_Cvar_VariableValue( "ui_hangarAmbient" ) );
}

static void Hangar_SetSlider( int control, float share ) {
	share = Com_Clamp( 0, 1, share );
	if ( control == LIGHT_KEY ) {
		trap_Cvar_SetValue( "ui_hangarKey", share * 2 );
	} else {
		trap_Cvar_SetValue( "ui_hangarAmbient", share );
	}
}

static void Hangar_DrawSlider( int control, int y, const char *label ) {
	float	share = Hangar_SliderShare( control );
	float	*color = hangarMenuInfo.lightControl == control ? colorWhite : hangarAccentColor;

	Hangar_Text( LIGHTUI_X, y - 11, label, UI_LEFT, hangarTextColor );
	Hangar_Text( LIGHTUI_X + LIGHTUI_W, y - 3, va( "%i%%", (int)( share * ( control == LIGHT_KEY ? 200 : 100 ) + 0.5f ) ),
		UI_RIGHT, hangarDimColor );
	UI_FillRect( LIGHTUI_X, y, SLIDER_W, SLIDER_H, hangarBarColor );
	UI_FillRect( LIGHTUI_X, y, SLIDER_W * share, SLIDER_H, color );
	UI_DrawRect( LIGHTUI_X, y, SLIDER_W, SLIDER_H, hangarBorderColor );
	UI_FillRect( LIGHTUI_X + SLIDER_W * share - 1.5f, y - 2, 3, SLIDER_H + 4, colorWhite );
}

static void Hangar_Dot( float x, float y, float size, float *color ) {
	UI_FillRect( x - size / 2, y - size / 2, size, size, color );
}

static void Hangar_Segment( float x0, float y0, float x1, float y1, float *color ) {
	float	length = sqrt( ( x1 - x0 ) * ( x1 - x0 ) + ( y1 - y0 ) * ( y1 - y0 ) );
	int		steps = (int)length + 1, step;

	for ( step = 0 ; step <= steps ; step++ ) {
		Hangar_Dot( x0 + ( x1 - x0 ) * step / steps, y0 + ( y1 - y0 ) * step / steps, 1.5f, color );
	}
}

/*
the dial: seen from above, the camera at the bottom, the robot in the middle; the
light at the yaw angle, as far from the middle as its pitch is low (overhead - the
middle, 25 degrees - nearly the rim)
*/
static void Hangar_LightPoint( float *x, float *y ) {
	float	reach = cos( DEG2RAD( hangarMenuInfo.lightPitch ) ) * DIAL_R;

	*x = DIAL_X + sin( DEG2RAD( hangarMenuInfo.lightYaw ) ) * reach;
	*y = DIAL_Y + cos( DEG2RAD( hangarMenuInfo.lightYaw ) ) * reach;
}

static void Hangar_SetLightFromDial( float x, float y ) {
	float	dx = x - DIAL_X, dy = y - DIAL_Y;
	float	share = sqrt( dx * dx + dy * dy ) / DIAL_R;

	if ( share > 1 ) {
		share = 1;
	}
	if ( dx * dx + dy * dy > 1 ) {
		hangarMenuInfo.lightYaw = AngleNormalize180( RAD2DEG( atan2( dx, dy ) ) );
	}
	hangarMenuInfo.lightPitch = Com_Clamp( LIGHT_MIN_PITCH, LIGHT_MAX_PITCH, RAD2DEG( atan2( sqrt( 1 - share * share ), share ) ) );	// acos: not in the QVM library
}

static void Hangar_DrawLightControls( void ) {
	static vec4_t	sunColor = { 1.0f, 0.92f, 0.45f, 1.0f };
	float			lightX, lightY, dx, dy, length;
	int				step;

	if ( !trap_Cvar_VariableValue( "ui_hangarLight" ) ) {
		return;
	}
	UI_FillRect( LIGHTUI_X - 5, LIGHTUI_Y - 4, LIGHTUI_W + 10, DIAL_Y + DIAL_R + 17 - LIGHTUI_Y, hangarPanelColor );
	Hangar_DrawSlider( LIGHT_KEY, SLIDER_KEY_Y, "KEY LIGHT" );
	Hangar_DrawSlider( LIGHT_AMBIENT, SLIDER_AMBIENT_Y, "AMBIENT" );
	Hangar_Text( LIGHTUI_X, DIAL_Y - DIAL_R - 13, "FROM", UI_LEFT, hangarTextColor );
	for ( step = 0 ; step < 36 ; step++ ) {
		float	angle = 2 * M_PI * step / 36;
		Hangar_Dot( DIAL_X + cos( angle ) * DIAL_R, DIAL_Y + sin( angle ) * DIAL_R, 1.5f,
			hangarMenuInfo.lightControl == LIGHT_DIAL ? colorWhite : hangarBorderColor );
	}
	Hangar_Dot( DIAL_X, DIAL_Y, 3, hangarDimColor );						// the robot
	Hangar_Text( DIAL_X, DIAL_Y + DIAL_R + 3, "CAMERA", UI_CENTER, hangarDimColor );
	Hangar_LightPoint( &lightX, &lightY );
	dx = DIAL_X - lightX; dy = DIAL_Y - lightY;
	length = sqrt( dx * dx + dy * dy );
	if ( length > 5 ) {
		// the arrow from the light to the robot, the head at the robot
		float	ux = dx / length, uy = dy / length;
		float	tipX = DIAL_X - ux * 3, tipY = DIAL_Y - uy * 3;
		Hangar_Segment( lightX, lightY, tipX, tipY, sunColor );
		Hangar_Segment( tipX, tipY, tipX - ux * 5 + uy * 3, tipY - uy * 5 - ux * 3, sunColor );
		Hangar_Segment( tipX, tipY, tipX - ux * 5 - uy * 3, tipY - uy * 5 + ux * 3, sunColor );
	}
	Hangar_Dot( lightX, lightY, 4, sunColor );
	Hangar_Text( LIGHTUI_X + LIGHTUI_W, DIAL_Y - DIAL_R - 13, va( "%i DEG", (int)hangarMenuInfo.lightPitch ), UI_RIGHT, hangarDimColor );
}

/*
a click on a light control: qtrue - taken (no turning of the robot)
*/
static qboolean Hangar_LightControlClick( void ) {
	float	dx, dy;

	if ( !trap_Cvar_VariableValue( "ui_hangarLight" ) ) {
		return qfalse;
	}
	if ( uis.cursorx >= LIGHTUI_X - 4 && uis.cursorx <= LIGHTUI_X + SLIDER_W + 4 ) {
		if ( uis.cursory >= SLIDER_KEY_Y - 5 && uis.cursory <= SLIDER_KEY_Y + SLIDER_H + 5 ) {
			hangarMenuInfo.lightControl = LIGHT_KEY;
			return qtrue;
		}
		if ( uis.cursory >= SLIDER_AMBIENT_Y - 5 && uis.cursory <= SLIDER_AMBIENT_Y + SLIDER_H + 5 ) {
			hangarMenuInfo.lightControl = LIGHT_AMBIENT;
			return qtrue;
		}
	}
	dx = uis.cursorx - DIAL_X; dy = uis.cursory - DIAL_Y;
	if ( dx * dx + dy * dy <= ( DIAL_R + 5 ) * ( DIAL_R + 5 ) ) {
		hangarMenuInfo.lightControl = LIGHT_DIAL;
		return qtrue;
	}
	return qfalse;
}

static void Hangar_UpdateLightControl( void ) {
	if ( hangarMenuInfo.lightControl == LIGHT_NONE ) {
		return;
	}
	if ( !trap_Key_IsDown( K_MOUSE1 ) ) {
		hangarMenuInfo.lightControl = LIGHT_NONE;
		return;
	}
	if ( hangarMenuInfo.lightControl == LIGHT_DIAL ) {
		Hangar_SetLightFromDial( uis.cursorx, uis.cursory );
	} else {
		Hangar_SetSlider( hangarMenuInfo.lightControl, ( uis.cursorx - LIGHTUI_X ) / (float)SLIDER_W );
	}
}


/*
=================
Colour of the COLOR paint

WALKER 01.12.2026: in the top right corner of the preview while the selected robot has the
COLOR paint: 24 ready colours and the R, G, B sliders. The robot takes the colour at once
(the renderer tints the grey paint of its "color" atlas, materialTint); the account is
saved on a swatch, and for a slider when the button is let go
=================
*/
// WALKER 02.12.2026: a narrow tall panel (60 wide instead of 111) - it took the room of the
// model: swatches in 3 columns, the R, G, B sliders vertical under them
#define PICKER_COLUMNS		3
#define PICKER_ROWS			8
#define PICKER_CELL			14
#define PICKER_GAP			3
#define PICKER_W			( PICKER_COLUMNS * ( PICKER_CELL + PICKER_GAP ) - PICKER_GAP )
// 03.12.2026: under the PAINT button, as wide as it
#define PICKER_X			( PAINT_X + ( PAINT_W - PICKER_W ) / 2 )
#define PICKER_TOP			( PAINT_Y + CONTROL_H + 3 )		// the panel
#define PICKER_Y			( PICKER_TOP + 29 )		// the swatches; the title and the colour above them
#define PICKER_SLIDER_Y		( PICKER_Y + PICKER_ROWS * ( PICKER_CELL + PICKER_GAP ) + 14 )	// top of the bars
#define PICKER_SLIDER_H		88
#define PICKER_SLIDER_COLUMN	( ( PICKER_W + PICKER_GAP ) / 3 )
#define PICKER_SLIDER_X( channel )	( PICKER_X + PICKER_SLIDER_COLUMN * ( channel ) + ( PICKER_SLIDER_COLUMN - PICKER_GAP ) / 2 - 3 )
#define PICKER_SLIDER_WIDTH	6
#define PICKER_NONE			0
#define PICKER_RED			1		// the sliders: PICKER_RED + channel
#define PICKER_BOTTOM		( PICKER_SLIDER_Y + PICKER_SLIDER_H + 16 )

// military tones first, then bright ones, greys last
static const int hangarPalette[PICKER_COLUMNS * PICKER_ROWS] = {
	0x5f6b3c, 0x3e4a2c, 0x2f5a32, 0x9c8b5e, 0xc2a878, 0x6b4a2e,
	0x8a3b1e, 0xb02a22, 0xd0661c, 0xd8b224, 0x8aa832, 0x2e7a72,
	0x3a9cc0, 0x2f5fae, 0x26385e, 0x4e6478, 0x5e3a7e, 0xb0507a,
	0xe0d4b0, 0xd8d8d2, 0xa4a6a8, 0x6e7174, 0x46484a, 0x222224
};

static qboolean Hangar_PickerShown( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();

	return robot && robot->paint == ROBOT_PAINT_COLOR && !hangarMenuInfo.weaponView;
}

static void Hangar_ColorToVec( int color, vec4_t vec ) {
	vec[0] = ( ( color >> 16 ) & 255 ) / 255.0f;
	vec[1] = ( ( color >> 8 ) & 255 ) / 255.0f;
	vec[2] = ( color & 255 ) / 255.0f;
	vec[3] = 1.0f;
}

static void Hangar_DrawColorPicker( void ) {
	static const char	*channelNames[3] = { "R", "G", "B" };
	accountRobot_t		*robot = Hangar_SelectedRobot();
	vec4_t				swatch;
	int					index, channel;

	if ( !Hangar_PickerShown() ) {
		return;
	}
	UI_FillRect( PAINT_X, PICKER_TOP, PAINT_W, PICKER_BOTTOM - PICKER_TOP, hangarPanelColor );
	Hangar_Text( PICKER_X, PICKER_TOP + 3, "COLOR", UI_LEFT, hangarTextColor );
	Hangar_ColorToVec( robot->color, swatch );		// the current colour: a bar under the title
	UI_FillRect( PICKER_X, PICKER_Y - 15, PICKER_W, 9, swatch );
	UI_DrawRect( PICKER_X, PICKER_Y - 15, PICKER_W, 9, hangarBorderColor );
	for ( index = 0 ; index < PICKER_COLUMNS * PICKER_ROWS ; index++ ) {
		int		x = PICKER_X + ( index % PICKER_COLUMNS ) * ( PICKER_CELL + PICKER_GAP );
		int		y = PICKER_Y + ( index / PICKER_COLUMNS ) * ( PICKER_CELL + PICKER_GAP );

		Hangar_ColorToVec( hangarPalette[index], swatch );
		UI_FillRect( x, y, PICKER_CELL, PICKER_CELL, swatch );
		if ( hangarPalette[index] == robot->color ) {
			UI_DrawRect( x - 1, y - 1, PICKER_CELL + 2, PICKER_CELL + 2, colorWhite );
		} else {
			UI_DrawRect( x, y, PICKER_CELL, PICKER_CELL, hangarBorderColor );
		}
	}
	for ( channel = 0 ; channel < 3 ; channel++ ) {
		int		x = PICKER_SLIDER_X( channel ), centre = x + PICKER_SLIDER_WIDTH / 2;
		int		value = ( robot->color >> ( 16 - 8 * channel ) ) & 255;
		float	filled = PICKER_SLIDER_H * value / 255.0f;
		vec4_t	fill = { 0.25f, 0.25f, 0.25f, 1.0f };

		fill[channel] = 0.95f;
		Hangar_Text( centre, PICKER_SLIDER_Y - 11, channelNames[channel], UI_CENTER, hangarDimColor );
		UI_FillRect( x, PICKER_SLIDER_Y, PICKER_SLIDER_WIDTH, PICKER_SLIDER_H, hangarBarColor );
		UI_FillRect( x, PICKER_SLIDER_Y + PICKER_SLIDER_H - filled, PICKER_SLIDER_WIDTH, filled,
			hangarMenuInfo.pickerControl == PICKER_RED + channel ? colorWhite : fill );
		UI_DrawRect( x, PICKER_SLIDER_Y, PICKER_SLIDER_WIDTH, PICKER_SLIDER_H, hangarBorderColor );
		UI_FillRect( x - 2, PICKER_SLIDER_Y + PICKER_SLIDER_H - filled - 1.5f, PICKER_SLIDER_WIDTH + 4, 3, colorWhite );
		Hangar_Text( centre, PICKER_SLIDER_Y + PICKER_SLIDER_H + 5, va( "%i", value ), UI_CENTER, hangarDimColor );
	}
}

static void Hangar_SaveColor( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();

	if ( robot && UI_OnlineHangar( "paint", va( "\"bay\":%i,\"color\":%i", hangarMenuInfo.selected, robot->color ),
		hangarMenuInfo.message, sizeof( hangarMenuInfo.message ) ) ) {
		return;		// the colour is shown already; the answer of the server keeps it
	}
	UI_AccountSave();
	UI_AccountUpdate();		// walker_robots with the new colour
}

static void Hangar_UpdatePicker( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	int				channel, value, shift;
	float			share;

	if ( hangarMenuInfo.pickerControl == PICKER_NONE ) {
		return;
	}
	if ( !trap_Key_IsDown( K_MOUSE1 ) || !robot ) {
		hangarMenuInfo.pickerControl = PICKER_NONE;
		if ( hangarMenuInfo.pickerChanged ) {
			hangarMenuInfo.pickerChanged = qfalse;
			Hangar_SaveColor();
		}
		return;
	}
	channel = hangarMenuInfo.pickerControl - PICKER_RED;
	share = Com_Clamp( 0, 1, ( PICKER_SLIDER_Y + PICKER_SLIDER_H - uis.cursory ) / (float)PICKER_SLIDER_H );	// up - more
	value = (int)( share * 255 + 0.5f );
	shift = 16 - 8 * channel;
	if ( ( ( robot->color >> shift ) & 255 ) != value ) {
		// without "~": the original interpreter of the QVM complements into the wrong slot
		robot->color += ( value - ( ( robot->color >> shift ) & 255 ) ) << shift;
		hangarMenuInfo.pickerChanged = qtrue;
	}
}

/*
a click on the colour picker: qtrue - taken (no turning of the robot)
*/
static qboolean Hangar_PickerClick( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	int				column, row, channel;

	if ( !Hangar_PickerShown() ) {
		return qfalse;
	}
	if ( uis.cursorx < PAINT_X || uis.cursorx > PAINT_X + PAINT_W ||
		uis.cursory < PICKER_TOP || uis.cursory > PICKER_BOTTOM ) {
		return qfalse;
	}
	column = ( uis.cursorx - PICKER_X ) / ( PICKER_CELL + PICKER_GAP );
	row = ( uis.cursory - PICKER_Y ) / ( PICKER_CELL + PICKER_GAP );
	if ( uis.cursorx >= PICKER_X && uis.cursory >= PICKER_Y && column < PICKER_COLUMNS && row < PICKER_ROWS ) {
		if ( robot->color != hangarPalette[row * PICKER_COLUMNS + column] ) {
			robot->color = hangarPalette[row * PICKER_COLUMNS + column];
			Hangar_SaveColor();
		}
		return qtrue;
	}
	for ( channel = 0 ; channel < 3 ; channel++ ) {
		int		x = PICKER_SLIDER_X( channel );

		if ( uis.cursorx >= x - 5 && uis.cursorx <= x + PICKER_SLIDER_WIDTH + 5 &&
			uis.cursory >= PICKER_SLIDER_Y - 5 && uis.cursory <= PICKER_SLIDER_Y + PICKER_SLIDER_H + 5 ) {
			hangarMenuInfo.pickerControl = PICKER_RED + channel;
			Hangar_UpdatePicker();
			return qtrue;
		}
	}
	return qtrue;		// the panel itself
}


/*
=================
Hangar_Pan

WALKER 30.11.2026: shifts the preview by the given part of its half width on the screen;
divided by the zoom, so the model keeps up with the mouse at any zoom
=================
*/
static void Hangar_Pan( float right, float down ) {
	float	zoom = hangarMenuInfo.previewZoom > 0 ? hangarMenuInfo.previewZoom : 1;

	hangarMenuInfo.previewPanX += right / zoom;
	hangarMenuInfo.previewPanY += down / zoom;
	if ( hangarMenuInfo.previewPanX > PAN_LIMIT ) hangarMenuInfo.previewPanX = PAN_LIMIT;
	if ( hangarMenuInfo.previewPanX < -PAN_LIMIT ) hangarMenuInfo.previewPanX = -PAN_LIMIT;
	if ( hangarMenuInfo.previewPanY > PAN_LIMIT ) hangarMenuInfo.previewPanY = PAN_LIMIT;
	if ( hangarMenuInfo.previewPanY < -PAN_LIMIT ) hangarMenuInfo.previewPanY = -PAN_LIMIT;
}


/*
=================
Hangar_DrawPreview
=================
*/
static void Hangar_DrawPreview( void *self ) {
	playerInfo_t	*player;

	player = Hangar_SelectedRobot() ? &hangarMenuInfo.players[hangarMenuInfo.selected] : &hangarMenuInfo.shopPlayer;
	uiPlayerOrbit = qtrue;
	uiPlayerOrbitPitch = hangarMenuInfo.previewPitch;
	uiPlayerOrbitRoll = hangarMenuInfo.previewRoll;
	uiPlayerOrbitZoom = hangarMenuInfo.previewZoom;
	uiPlayerOrbitPanX = hangarMenuInfo.previewPanX;
	uiPlayerOrbitPanY = hangarMenuInfo.previewPanY;
	uiPlayerStudioLight = trap_Cvar_VariableValue( "ui_hangarLight" ) != 0;
	uiPlayerLightYaw = hangarMenuInfo.lightYaw;
	uiPlayerLightPitch = hangarMenuInfo.lightPitch;
	if ( hangarMenuInfo.weaponView ) {
		// WALKER 30.11.2026: the weapon of the selected slot alone (the shop robot: its default one)
		accountRobot_t	*robot = Hangar_SelectedRobot();
		accountWeapon_t	*weapon = Hangar_SlotWeapon( hangarMenuInfo.selectedSlot );
		int				type = -1, level = 1;

		if ( robot ) {
			if ( weapon ) {
				type = weapon->type;
				level = weapon->level;
			}
		} else if ( hangarMenuInfo.selectedSlot < bg_robots[hangarMenuInfo.shopType].numSlots ) {
			type = bg_robots[hangarMenuInfo.shopType].defaultWeapon[hangarMenuInfo.selectedSlot];
		}
		if ( type >= 0 && type < RWEAPON_COUNT ) {
			vec3_t	angles;

			VectorSet( angles, hangarMenuInfo.previewPitch, hangarMenuInfo.previewYaw, hangarMenuInfo.previewRoll );
			UI_DrawRobotWeapon( PREVIEW_X, PREVIEW_Y, PREVIEW_W, PREVIEW_H - 24, hangarMenuInfo.weaponModels[type],
				UI_RobotWeaponBarrel( type ), angles, hangarMenuInfo.previewZoom, uis.realtime );
			Hangar_TextTiny( PREVIEW_X + PREVIEW_W / 2, PREVIEW_BOTTOM - 30,
				va( "%s  LV %i", bg_robotWeapons[type].title, level ), UI_CENTER, hangarTextColor );
			// 30.11.2026: what it is and the slot it goes into
			Hangar_Text( PREVIEW_X + PREVIEW_W / 2, PREVIEW_BOTTOM - 14, bg_robotWeapons[type].description, UI_CENTER, hangarDimColor );
		} else {
			Hangar_Text( PREVIEW_X + PREVIEW_W / 2, PREVIEW_Y + PREVIEW_H / 2, "THE SLOT IS EMPTY", UI_CENTER, hangarDimColor );
		}
	} else if ( trap_Cvar_VariableValue( "ui_hangarNoWeapons" ) ) {
		// WALKER 30.11.2026: the robot without its weapons
		qhandle_t	models[ROBOT_MAX_SLOTS], barrels[ROBOT_MAX_SLOTS];

		memcpy( models, player->slotModels, sizeof( models ) );
		memcpy( barrels, player->slotBarrels, sizeof( barrels ) );
		memset( player->slotModels, 0, sizeof( models ) );
		memset( player->slotBarrels, 0, sizeof( barrels ) );
		Hangar_FaceYaw( player, hangarMenuInfo.previewYaw );
		UI_DrawPlayer( PREVIEW_X, PREVIEW_Y, PREVIEW_W, PREVIEW_H - 24, player, uis.realtime / 2 );
		memcpy( player->slotModels, models, sizeof( models ) );
		memcpy( player->slotBarrels, barrels, sizeof( barrels ) );
	} else {
		Hangar_FaceYaw( player, hangarMenuInfo.previewYaw );
		UI_DrawPlayer( PREVIEW_X, PREVIEW_Y, PREVIEW_W, PREVIEW_H - 24, player, uis.realtime / 2 );
	}
	uiPlayerOrbit = qfalse;
	uiPlayerOrbitPanX = uiPlayerOrbitPanY = 0;
	uiPlayerStudioLight = qfalse;
	Hangar_DrawLightControls();
	Hangar_DrawColorPicker();
	if ( hangarMenuInfo.message[0] ) {
		Hangar_TextTiny( PREVIEW_X + PREVIEW_W / 2, PREVIEW_Y + 32, hangarMenuInfo.message, UI_CENTER, color_yellow );
	}
	// 03.12.2026: one line in the small 4x8 font, white, at the top
	UI_DrawString( PREVIEW_X + PREVIEW_W / 2, HINTS_Y, trap_Cvar_VariableValue( "ui_hangarLight" )
		? "LMB turn   RMB roll   wheel zoom   CTRL+LMB shift   light: MMB, SHIFT+LMB, dial"
		: "LMB turn   RMB roll   wheel zoom   CTRL+LMB shift", UI_CENTER | UI_MICROFONT, colorWhite );
}


/*
=================
Hangar_DrawBay
=================
*/
static void Hangar_DrawBay( void *self ) {
	menubitmap_s	*bay;
	int				index;
	qboolean		focus;
	float			*color;
	char			label[64];

	bay = (menubitmap_s *)self;
	index = bay->generic.id - ID_BAY0;
	focus = ( bay->generic.parent->cursor == bay->generic.menuPosition );

	UI_FillRect( bay->generic.x, bay->generic.y, bay->width, bay->height, hangarPanelColor );
	if ( index < uiAccount.numRobots ) {
		accountRobot_t	*robot = &uiAccount.robots[index];
		Hangar_FaceYaw( &hangarMenuInfo.players[index], hangarMenuInfo.bayYaw + index * 25 );
		UI_DrawPlayer( bay->generic.x + 4, bay->generic.y + 2, bay->width - 8, bay->height - 13, &hangarMenuInfo.players[index], uis.realtime / 2 );
		Com_sprintf( label, sizeof( label ), "%s  LV %i", bg_robots[robot->type].title, robot->level );
		if ( !UI_AccountRobotReady( robot ) ) {
			Hangar_Text( bay->generic.x + bay->width / 2, bay->generic.y + 4, robot->upgrading ? "UPGRADING" : "NOT READY",
				UI_CENTER, color_yellow );
		}
	} else {
		Q_strncpyz( label, "+ BUY", sizeof( label ) );
	}

	UI_DrawHandlePic( bay->generic.x, bay->generic.y, bay->width, bay->height,
		index == hangarMenuInfo.selected ? hangarMenuInfo.baySelectedShader : hangarMenuInfo.bayShader );

	color = ( index == hangarMenuInfo.selected ) ? hangarAccentColor : ( focus ? colorWhite : hangarDimColor );
	Hangar_Text( bay->generic.x + bay->width / 2, bay->generic.y + bay->height - 12, label, UI_CENTER, color );
}


/*
=================
Hangar_Draw
=================
*/
static void Hangar_Draw( void ) {
	int		now;
	float	seconds;

	UI_AccountUpdate();		// upgrades whose time is up
	Hangar_UpdateButtons();
	Hangar_SyncModels();	// after the buttons: the page of the storage is settled there

	now = uis.realtime;
	seconds = hangarMenuInfo.lastTime ? ( now - hangarMenuInfo.lastTime ) * 0.001f : 0;
	hangarMenuInfo.lastTime = now;

	if ( hangarMenuInfo.dragging && !trap_Key_IsDown( K_MOUSE1 ) ) {
		hangarMenuInfo.dragging = qfalse;
	}
	if ( hangarMenuInfo.panning && !trap_Key_IsDown( K_MOUSE1 ) ) {
		hangarMenuInfo.panning = qfalse;
	}
	if ( hangarMenuInfo.rolling && !trap_Key_IsDown( K_MOUSE2 ) ) {
		hangarMenuInfo.rolling = qfalse;
	}
	if ( hangarMenuInfo.lighting && !trap_Key_IsDown( K_MOUSE3 ) && !trap_Key_IsDown( K_MOUSE1 ) ) {
		hangarMenuInfo.lighting = qfalse;
	}
	Hangar_UpdateLightControl();
	Hangar_UpdatePicker();
	if ( hangarMenuInfo.lighting ) {
		// the light goes the way the mouse does; not lower than 25 degrees (the
		// shadow volumes must reach the floor) and not past the top
		hangarMenuInfo.lightYaw = AngleNormalize180( hangarMenuInfo.lightYaw + ( uis.cursorx - hangarMenuInfo.dragLastX ) * DRAG_SPEED );
		hangarMenuInfo.lightPitch -= ( uis.cursory - hangarMenuInfo.dragLastY ) * DRAG_SPEED;
		if ( hangarMenuInfo.lightPitch < LIGHT_MIN_PITCH ) {
			hangarMenuInfo.lightPitch = LIGHT_MIN_PITCH;
		} else if ( hangarMenuInfo.lightPitch > LIGHT_MAX_PITCH ) {
			hangarMenuInfo.lightPitch = LIGHT_MAX_PITCH;
		}
	} else if ( hangarMenuInfo.panning ) {
		// the model follows the mouse: travel in half widths of the preview, divided by the zoom
		Hangar_Pan( ( uis.cursorx - hangarMenuInfo.dragLastX ) / ( PREVIEW_W * 0.5f ),
			( uis.cursory - hangarMenuInfo.dragLastY ) / ( PREVIEW_W * 0.5f ) );
	} else if ( hangarMenuInfo.dragging ) {
		hangarMenuInfo.previewYaw += ( uis.cursorx - hangarMenuInfo.dragLastX ) * DRAG_SPEED;
		hangarMenuInfo.previewPitch += ( uis.cursory - hangarMenuInfo.dragLastY ) * DRAG_SPEED;
	} else if ( hangarMenuInfo.rolling ) {
		hangarMenuInfo.previewRoll += ( uis.cursorx - hangarMenuInfo.dragLastX ) * DRAG_SPEED;
	} else if ( trap_Cvar_VariableValue( "ui_hangarAutoRotate" ) ) {
		hangarMenuInfo.previewYaw += TURN_SPEED * seconds;
	}
	hangarMenuInfo.dragLastX = uis.cursorx;
	hangarMenuInfo.dragLastY = uis.cursory;
	hangarMenuInfo.previewYaw = AngleMod( hangarMenuInfo.previewYaw );
	if ( hangarMenuInfo.previewPitch > PITCH_LIMIT ) {
		hangarMenuInfo.previewPitch = PITCH_LIMIT;
	} else if ( hangarMenuInfo.previewPitch < -PITCH_LIMIT ) {
		hangarMenuInfo.previewPitch = -PITCH_LIMIT;
	}
	hangarMenuInfo.previewRoll = AngleNormalize180( hangarMenuInfo.previewRoll );
	if ( trap_Cvar_VariableValue( "ui_hangarAutoRotate" ) ) {
		hangarMenuInfo.bayYaw = AngleMod( hangarMenuInfo.bayYaw + TURN_SPEED * 0.5f * seconds );
	}

	UI_DrawHandlePic( 0, 0, SCREEN_WIDTH, SCREEN_HEIGHT, hangarMenuInfo.backgroundShader );

	// top bar: pilot, money
	UI_FillRect( 0, 0, SCREEN_WIDTH, TOPBAR_H, hangarBarColor );
	UI_FillRect( 0, TOPBAR_H, SCREEN_WIDTH, 1, hangarRuleColor );
	Hangar_TextTiny( 10, 5, uiAccount.nick, UI_LEFT, hangarTextColor );
	if ( UI_AccountFree() ) {
		// WALKER 04.12.2026: a local pilot - the squad for the local games, nothing to pay
		Hangar_TextTiny( 10 + ( strlen( uiAccount.nick ) + 2 ) * TINYFONT_WIDTH, 5, "LOCAL PILOT: THE SQUAD FOR LOCAL GAMES",
			UI_LEFT, hangarDimColor );
		Hangar_TextTiny( 630, 5, va( "LEVEL %i (THE GAME SERVER SETS IT)", UI_AccountFreeLevel() ), UI_RIGHT, hangarGreenColor );
	} else {
		Hangar_TextTiny( 10 + ( strlen( uiAccount.nick ) + 2 ) * TINYFONT_WIDTH, 5, va( "PILOT LEVEL %i", uiAccount.level ), UI_LEFT, hangarDimColor );
		Hangar_TextTiny( 630, 5, va( "%s PTS", Hangar_Number( uiAccount.points ) ), UI_RIGHT, hangarGreenColor );
		Hangar_TextTiny( 630 - 14 * TINYFONT_WIDTH, 5, va( "%s CR", Hangar_Number( uiAccount.currency ) ), UI_RIGHT, hangarMoneyColor );
	}

	Hangar_DrawPanel();

	// the band of the bays
	UI_FillRect( 0, BAY_Y - 4, SCREEN_WIDTH, SCREEN_HEIGHT - BAY_Y + 4, hangarBarColor );
	UI_FillRect( 0, BAY_Y - 4, SCREEN_WIDTH, 1, hangarRuleColor );
	Hangar_TextTiny( BACK_X + CARD_W / 2, BAY_Y + 4, "HANGAR", UI_CENTER, colorWhite );		// 03.12.2026: over BACK

	uiPlayerStill = qtrue;			// WALKER 30.11.2026: every robot of the hangar stands still
	Menu_Draw( &hangarMenuInfo.menu );
	uiPlayerStill = qfalse;
}


/*
=================
Hangar_OverViewButton

WALKER 03.12.2026: the cursor is on a button standing in the preview (the view column, PAINT):
the click goes to the button, not to the turning of the robot
=================
*/
static qboolean Hangar_OverViewButton( void ) {
	hangarButton_t	*buttons[6];
	int				index;

	buttons[0] = &hangarMenuInfo.autoRotate;
	buttons[1] = &hangarMenuInfo.resetView;
	buttons[2] = &hangarMenuInfo.light;
	buttons[3] = &hangarMenuInfo.weaponsShown;
	buttons[4] = &hangarMenuInfo.viewWeapon;
	buttons[5] = &hangarMenuInfo.paint;
	for ( index = 0; index < 6; index++ ) {
		menucommon_s	*item = &buttons[index]->item.generic;

		if ( !( item->flags & QMF_HIDDEN ) && uis.cursorx >= item->left && uis.cursorx <= item->right
			&& uis.cursory >= item->top && uis.cursory <= item->bottom ) {
			return qtrue;
		}
	}
	return qfalse;
}


/*
=================
Hangar_Key
=================
*/
static sfxHandle_t Hangar_Key( int key ) {
	switch ( key ) {
	case K_MOUSE1:
	case K_MOUSE2:
	case K_MOUSE3:
		if ( uis.cursorx >= PREVIEW_X && uis.cursorx <= PREVIEW_X + PREVIEW_W &&
			uis.cursory >= PREVIEW_Y && uis.cursory < PREVIEW_BOTTOM && !Hangar_OverViewButton() &&
			!( hangarMenuInfo.strip != STRIP_NONE && uis.cursory >= STRIP_Y ) ) {
			if ( key == K_MOUSE1 && Hangar_PickerClick() ) {
				return 0;
			}
			if ( key == K_MOUSE1 && Hangar_LightControlClick() ) {
				Hangar_UpdateLightControl();
				return 0;
			}
			if ( key == K_MOUSE3 || ( key == K_MOUSE1 && trap_Key_IsDown( K_SHIFT ) ) ) {
				hangarMenuInfo.lighting = qtrue;
			} else if ( key == K_MOUSE1 && trap_Key_IsDown( K_CTRL ) ) {
				hangarMenuInfo.panning = qtrue;		// WALKER 30.11.2026: Ctrl + left button: the shift
			} else if ( key == K_MOUSE1 ) {
				hangarMenuInfo.dragging = qtrue;
			} else {
				hangarMenuInfo.rolling = qtrue;
			}
			hangarMenuInfo.dragLastX = uis.cursorx;
			hangarMenuInfo.dragLastY = uis.cursory;
			return 0;
		}
		break;
	case K_LEFTARROW:
	case K_KP_LEFTARROW:
		if ( trap_Key_IsDown( K_CTRL ) ) {
			Hangar_Pan( -1 * PAN_KEY_STEP, 0 * PAN_KEY_STEP );
			return 0;
		}
		hangarMenuInfo.previewYaw -= KEY_STEP;
		return 0;
	case K_RIGHTARROW:
	case K_KP_RIGHTARROW:
		if ( trap_Key_IsDown( K_CTRL ) ) {
			Hangar_Pan( 1 * PAN_KEY_STEP, 0 * PAN_KEY_STEP );
			return 0;
		}
		hangarMenuInfo.previewYaw += KEY_STEP;
		return 0;
	case K_UPARROW:
	case K_KP_UPARROW:
		if ( trap_Key_IsDown( K_CTRL ) ) {
			Hangar_Pan( 0 * PAN_KEY_STEP, -1 * PAN_KEY_STEP );
			return 0;
		}
		hangarMenuInfo.previewPitch -= KEY_STEP;
		return 0;
	case K_DOWNARROW:
	case K_KP_DOWNARROW:
		if ( trap_Key_IsDown( K_CTRL ) ) {
			Hangar_Pan( 0 * PAN_KEY_STEP, 1 * PAN_KEY_STEP );
			return 0;
		}
		hangarMenuInfo.previewPitch += KEY_STEP;
		return 0;
	case K_PGUP:
	case K_KP_PGUP:
		hangarMenuInfo.previewRoll -= KEY_STEP;
		return 0;
	case K_PGDN:
	case K_KP_PGDN:
		hangarMenuInfo.previewRoll += KEY_STEP;
		return 0;
	case K_HOME:
	case K_KP_HOME:
		hangarMenuInfo.previewYaw = 150;
		hangarMenuInfo.previewPitch = 0;
		hangarMenuInfo.previewRoll = 0;
		hangarMenuInfo.previewZoom = 1;
		hangarMenuInfo.previewPanX = hangarMenuInfo.previewPanY = 0;
		hangarMenuInfo.lightYaw = LIGHT_DEFAULT_YAW;
		hangarMenuInfo.lightPitch = LIGHT_DEFAULT_PITCH;
		return 0;
	case K_MWHEELUP:
	case K_KP_PLUS:
	case '=':
		hangarMenuInfo.previewZoom *= ZOOM_STEP;
		if ( hangarMenuInfo.previewZoom > ZOOM_MAX ) {
			hangarMenuInfo.previewZoom = ZOOM_MAX;
		}
		return 0;
	case K_MWHEELDOWN:
	case K_KP_MINUS:
	case '-':
		hangarMenuInfo.previewZoom /= ZOOM_STEP;
		if ( hangarMenuInfo.previewZoom < ZOOM_MIN ) {
			hangarMenuInfo.previewZoom = ZOOM_MIN;
		}
		return 0;
	case K_ESCAPE:
		if ( hangarMenuInfo.strip != STRIP_NONE ) {
			hangarMenuInfo.strip = STRIP_NONE;		// out of the card list first
			return 0;
		}
		break;
	}
	return Menu_DefaultKey( &hangarMenuInfo.menu, key );
}


/*
=================
Hangar_Spend

takes points or credits; qfalse with a message when there are not enough
=================
*/
/*
=================
Hangar_Online

WALKER 03.12.2026 (stage 5): a pilot of the account server - the action goes to the server
(ui_online.c), its answer replaces the account; qfalse for a local pilot
=================
*/
static qboolean Hangar_Online( const char *operation, const char *fields ) {
	return UI_OnlineHangar( operation, fields, hangarMenuInfo.message, sizeof( hangarMenuInfo.message ) );
}

static qboolean Hangar_Spend( int points, int credits ) {
	if ( uiAccount.points < points ) {
		Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "Not enough development points: %i more needed",
			points - uiAccount.points );
		return qfalse;
	}
	if ( uiAccount.currency < credits ) {
		Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "Not enough credits: %s more needed",
			Hangar_Number( credits - uiAccount.currency ) );
		return qfalse;
	}
	uiAccount.points -= points;
	uiAccount.currency -= credits;
	return qtrue;
}


/*
=================
Hangar_UpgradeRobot

starts an upgrade of the robot, or finishes the running one for credits
=================
*/
static void Hangar_UpgradeRobot( void ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	int				now = UI_AccountTime();

	if ( !robot ) {
		return;
	}
	if ( Hangar_Online( "upgrade", va( "\"target\":\"robot\",\"bay\":%i", hangarMenuInfo.selected ) ) ) {
		return;
	}
	if ( robot->upgrading ) {
		if ( !Hangar_Spend( 0, BG_SpeedUpCost( robot->upgradeEnd - now ) ) ) {
			return;
		}
		robot->upgradeEnd = now;
	} else {
		if ( robot->level >= ROBOT_LEVELS || !Hangar_Spend( BG_RobotUpgradeCost( robot->level ), 0 ) ) {
			return;
		}
		robot->upgrading = qtrue;
		robot->upgradeEnd = now + BG_UpgradeTime( robot->level );
	}
	UI_AccountSave();
	UI_AccountUpdate();
}


/*
=================
Hangar_UpgradeWeapon

the same for the weapon in the selected slot
=================
*/
static void Hangar_UpgradeWeapon( void ) {
	accountWeapon_t	*weapon = Hangar_SlotWeapon( hangarMenuInfo.selectedSlot );
	int				now = UI_AccountTime();

	if ( !weapon ) {
		return;
	}
	if ( Hangar_Online( "upgrade", va( "\"target\":\"weapon\",\"weapon\":%i",
		Hangar_SelectedRobot()->slots[hangarMenuInfo.selectedSlot] ) ) ) {
		return;
	}
	if ( weapon->upgrading ) {
		if ( !Hangar_Spend( 0, BG_SpeedUpCost( weapon->upgradeEnd - now ) ) ) {
			return;
		}
		weapon->upgradeEnd = now;
	} else {
		if ( weapon->level >= WEAPON_LEVELS || !Hangar_Spend( BG_WeaponUpgradeCost( weapon->type, weapon->level ), 0 ) ) {
			return;
		}
		weapon->upgrading = qtrue;
		weapon->upgradeEnd = now + BG_UpgradeTime( weapon->level );
	}
	UI_AccountSave();
	UI_AccountUpdate();
}


/*
=================
Hangar_Choose

a row of the weapon list: put an owned weapon into the slot (taking it off the
robot that carries it), buy one and put it in, or empty the slot
=================
*/
static void Hangar_Choose( int index ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	int				kind, value, slot, price;

	if ( !robot || index < 0 || index >= hangarMenuInfo.numChoices ) {
		return;
	}
	kind = hangarMenuInfo.choiceKind[index];
	value = hangarMenuInfo.choiceValue[index];
	if ( uiAccount.online ) {
		const char	*fields = NULL;

		if ( kind == CHOICE_BUY ) {
			fields = va( "\"type\":\"%s\",\"bay\":%i,\"slot\":%i", bg_robotWeapons[value].id, hangarMenuInfo.selected,
				hangarMenuInfo.selectedSlot );
			Hangar_Online( "buy_weapon", fields );
		} else if ( kind == CHOICE_OWN || kind == CHOICE_EMPTY ) {
			fields = va( "\"bay\":%i,\"slot\":%i,\"weapon\":%i", hangarMenuInfo.selected, hangarMenuInfo.selectedSlot,
				kind == CHOICE_OWN ? value : -1 );
			Hangar_Online( "mount", fields );
		}
		hangarMenuInfo.strip = STRIP_NONE;
		return;
	}
	if ( kind == CHOICE_BUY ) {
		if ( uiAccount.numWeapons >= MAX_ACCOUNT_WEAPONS ) {
			Q_strncpyz( hangarMenuInfo.message, "The weapon store is full", sizeof( hangarMenuInfo.message ) );
			return;
		}
		if ( !Hangar_Spend( 0, Hangar_WeaponPrice( value ) ) ) {
			return;
		}
		price = Hangar_WeaponPrice( value );
		value = UI_AccountAddWeapon( value, 1 );
		if ( value >= 0 ) {
			uiAccount.weapons[value].paid = price;		// 02.12.2026: what the sale pays back from
		}
		kind = CHOICE_OWN;
	}
	if ( kind == CHOICE_OWN && value >= 0 ) {
		accountRobot_t	*carrier = UI_AccountWeaponCarrier( value, &slot, NULL );		// a bay or the storage
		if ( carrier ) {
			carrier->slots[slot] = -1;
		}
		robot->slots[hangarMenuInfo.selectedSlot] = value;
	} else if ( kind == CHOICE_EMPTY ) {
		robot->slots[hangarMenuInfo.selectedSlot] = -1;
	}
	hangarMenuInfo.strip = STRIP_NONE;
	UI_AccountSave();
	UI_AccountUpdate();
}


/*
=================
Hangar_SellAction, Hangar_Sell

WALKER 02.12.2026: selling the robot of the selected bay or the weapon of the selected
slot, after the answer of the confirmation
=================
*/
static void Hangar_SellAction( qboolean result ) {
	int		bay = hangarMenuInfo.sellBay, weapon = hangarMenuInfo.sellWeaponIndex, type, sum;

	if ( !result || bay < 0 || bay >= uiAccount.numRobots ) {
		return;
	}
	if ( uiAccount.online ) {
		if ( weapon >= 0 ) {
			Hangar_Online( "sell", va( "\"target\":\"weapon\",\"weapon\":%i", weapon ) );
			return;
		}
		Hangar_Online( "sell", va( "\"target\":\"robot\",\"bay\":%i", bay ) );
		if ( hangarMenuInfo.selected >= uiAccount.numRobots - 1 ) {
			hangarMenuInfo.selected = uiAccount.numRobots - 2;		// as after a local sale
		}
		hangarMenuInfo.selectedSlot = 0;
		hangarMenuInfo.strip = STRIP_NONE;
		return;
	}
	if ( weapon >= 0 ) {
		if ( weapon >= uiAccount.numWeapons ) {
			return;
		}
		type = uiAccount.weapons[weapon].type;
		sum = Hangar_SellPrice( uiAccount.weapons[weapon].paid );
		UI_AccountRemoveWeapon( weapon );
		Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s sold: +%s CR",
			bg_robotWeapons[type].title, Hangar_Number( sum ) );
	} else {
		if ( uiAccount.numRobots < 2 ) {
			return;
		}
		type = uiAccount.robots[bay].type;
		sum = Hangar_SellPrice( uiAccount.robots[bay].paid );
		UI_AccountRemoveRobot( bay );
		if ( hangarMenuInfo.selected >= uiAccount.numRobots ) {
			hangarMenuInfo.selected = uiAccount.numRobots - 1;
		}
		hangarMenuInfo.selectedSlot = 0;
		hangarMenuInfo.strip = STRIP_NONE;
		Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s sold: +%s CR, its weapons are in the store",
			bg_robots[type].title, Hangar_Number( sum ) );
	}
	uiAccount.currency += sum;
	UI_AccountSave();
	UI_AccountUpdate();
}

static void Hangar_Sell( qboolean weaponSale ) {
	accountRobot_t	*robot = Hangar_SelectedRobot();
	accountWeapon_t	*weapon;

	if ( !robot ) {
		return;
	}
	hangarMenuInfo.sellBay = hangarMenuInfo.selected;
	hangarMenuInfo.sellWeaponIndex = -1;
	if ( weaponSale ) {
		weapon = Hangar_SlotWeapon( hangarMenuInfo.selectedSlot );
		if ( !weapon ) {
			return;
		}
		if ( weapon->upgrading ) {
			Q_strncpyz( hangarMenuInfo.message, "The weapon is being upgraded", sizeof( hangarMenuInfo.message ) );
			return;
		}
		hangarMenuInfo.sellWeaponIndex = robot->slots[hangarMenuInfo.selectedSlot];
		UI_ConfirmMenu( UI_AccountFree() ? va( "REMOVE %s?", bg_robotWeapons[weapon->type].title )
			: va( "SELL %s LV %i FOR %s CR?", bg_robotWeapons[weapon->type].title, weapon->level,
			Hangar_Number( Hangar_SellPrice( weapon->paid ) ) ), NULL, Hangar_SellAction );
		return;
	}
	if ( uiAccount.numRobots < 2 ) {
		Q_strncpyz( hangarMenuInfo.message, "The last robot of the hangar is not sold", sizeof( hangarMenuInfo.message ) );
		return;
	}
	if ( robot->upgrading ) {
		Q_strncpyz( hangarMenuInfo.message, "The robot is being upgraded", sizeof( hangarMenuInfo.message ) );
		return;
	}
	UI_ConfirmMenu( UI_AccountFree() ? va( "REMOVE %s?", bg_robots[robot->type].title )
		: va( "SELL %s LV %i FOR %s CR?", bg_robots[robot->type].title, robot->level,
		Hangar_Number( Hangar_SellPrice( robot->paid ) ) ), NULL, Hangar_SellAction );
}


/*
=================
Hangar_Buy
=================
*/
static void Hangar_Buy( void ) {
	const robotInfo_t	*info = &bg_robots[hangarMenuInfo.shopType];

	if ( uiAccount.numRobots >= ROBOT_HANGAR_SIZE ) {
		return;
	}
	if ( uiAccount.online ) {
		hangarMenuInfo.selected = uiAccount.numRobots;		// the bay the server puts it in
		Hangar_Online( "buy_robot", va( "\"type\":\"%s\"", info->id ) );
		return;
	}
	if ( uiAccount.numWeapons + info->numSlots > MAX_ACCOUNT_WEAPONS ) {
		Q_strncpyz( hangarMenuInfo.message, "The weapon store is full", sizeof( hangarMenuInfo.message ) );
		return;
	}
	if ( !Hangar_Spend( 0, Hangar_RobotPrice( hangarMenuInfo.shopType ) ) ) {
		return;
	}
	hangarMenuInfo.selected = uiAccount.numRobots;
	if ( UI_AccountAddRobot( hangarMenuInfo.shopType ) ) {
		uiAccount.robots[uiAccount.numRobots - 1].paid = Hangar_RobotPrice( hangarMenuInfo.shopType );
	}
	UI_AccountSave();
	UI_AccountUpdate();
}


/*
=================
Hangar_CardChosen

WALKER 30.11.2026: a click on a card of the open list. Weapons: into the selected slot.
Storage (03.12.2026): a robot takes the selected bay (the robot there goes to the storage,
an empty bay is the first free one); a free weapon goes into the selected slot. Shop: a new
robot (free for now) into the hangar, in a full hangar into the storage
=================
*/
static void Hangar_CardChosen( int index ) {
	if ( index < 0 || index >= hangarMenuInfo.numCards ) {
		return;
	}
	if ( hangarMenuInfo.strip == STRIP_WEAPONS ) {
		Hangar_Choose( hangarMenuInfo.stripOffset + index );
		return;
	}
	if ( hangarMenuInfo.strip == STRIP_STORAGE && hangarMenuInfo.storageSection == SECTION_WEAPONS ) {
		// 03.12.2026: a free weapon into the selected slot, the weapon there goes to the storage
		accountRobot_t	*robot = Hangar_SelectedRobot();
		int				weapon = hangarMenuInfo.choiceValue[hangarMenuInfo.stripOffset + index];
		int				type = uiAccount.weapons[weapon].type;

		if ( !robot ) {
			Q_strncpyz( hangarMenuInfo.message, "Choose a robot in a bay first", sizeof( hangarMenuInfo.message ) );
			return;
		}
		if ( !Hangar_WeaponFits( weapon ) ) {
			Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s is %s, slot %i of %s is %s",
				bg_robotWeapons[type].title, bg_weaponClassNames[bg_robotWeapons[type].weaponClass],
				hangarMenuInfo.selectedSlot + 1, bg_robots[robot->type].title,
				bg_weaponClassNames[bg_robots[robot->type].slotClass[hangarMenuInfo.selectedSlot]] );
			return;
		}
		if ( Hangar_Online( "mount", va( "\"bay\":%i,\"slot\":%i,\"weapon\":%i", hangarMenuInfo.selected,
			hangarMenuInfo.selectedSlot, weapon ) ) ) {
			return;
		}
		robot->slots[hangarMenuInfo.selectedSlot] = weapon;
		Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s is in slot %i of %s",
			bg_robotWeapons[type].title, hangarMenuInfo.selectedSlot + 1, bg_robots[robot->type].title );
		UI_AccountSave();
		UI_AccountUpdate();
		return;
	}
	if ( hangarMenuInfo.strip == STRIP_STORAGE ) {
		// 03.12.2026: the robot takes the selected bay; the robot of the bay goes to the storage
		int		storedIndex = hangarMenuInfo.stripOffset + index;
		int		type = uiAccount.stored[storedIndex].type;

		if ( uiAccount.online ) {
			int		bay = Hangar_SelectedRobot() ? hangarMenuInfo.selected : -1;

			if ( bay < 0 ) {
				hangarMenuInfo.selected = uiAccount.numRobots;		// the first free bay
			}
			hangarMenuInfo.selectedSlot = 0;
			Hangar_Online( "swap_stored", va( "\"stored\":%i,\"bay\":%i", storedIndex, bay ) );
			return;
		}
		if ( Hangar_SelectedRobot() ) {
			UI_AccountSwapStored( storedIndex, hangarMenuInfo.selected );
		} else {
			UI_AccountSwapStored( storedIndex, -1 );		// the selected empty bay is the first free one
			hangarMenuInfo.selected = uiAccount.numRobots - 1;
		}
		hangarMenuInfo.selectedSlot = 0;
		Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s is in bay %i",
			bg_robots[type].title, hangarMenuInfo.selected + 1 );
		UI_AccountSave();
		UI_AccountUpdate();
		return;
	}
	if ( hangarMenuInfo.strip == STRIP_SHOP && hangarMenuInfo.shopSection == SECTION_WEAPONS ) {
		// 03.12.2026: a weapon of the shop goes to the storage (section WEAPONS)
		int		type = hangarMenuInfo.stripOffset + index, weapon;

		if ( type >= RWEAPON_COUNT ) {
			return;
		}
		if ( Hangar_Online( "buy_weapon", va( "\"type\":\"%s\"", bg_robotWeapons[type].id ) ) ) {
			return;
		}
		if ( uiAccount.numWeapons >= MAX_ACCOUNT_WEAPONS ) {
			Q_strncpyz( hangarMenuInfo.message, "The weapon store is full", sizeof( hangarMenuInfo.message ) );
			return;
		}
		if ( !Hangar_Spend( 0, Hangar_WeaponPrice( type ) ) ) {
			return;
		}
		weapon = UI_AccountAddWeapon( type, 1 );
		if ( weapon >= 0 ) {
			uiAccount.weapons[weapon].paid = Hangar_WeaponPrice( type );
		}
		Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s went to the storage",
			bg_robotWeapons[type].title );
		UI_AccountSave();
		UI_AccountUpdate();
		return;
	}
	if ( hangarMenuInfo.strip == STRIP_SHOP ) {
		int		type = hangarMenuInfo.stripOffset + index, result;

		if ( uiAccount.online ) {
			if ( uiAccount.numRobots < ROBOT_HANGAR_SIZE ) {
				hangarMenuInfo.selected = uiAccount.numRobots;		// the bay the server puts it in
				hangarMenuInfo.selectedSlot = 0;
			}
			Hangar_Online( "buy_robot", va( "\"type\":\"%s\"", bg_robots[type].id ) );
			return;
		}
		if ( uiAccount.numRobots >= ROBOT_HANGAR_SIZE && uiAccount.numStored >= ROBOT_STORAGE_SIZE ) {
			Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "The storage is full (%i robots)",
				ROBOT_STORAGE_SIZE );
			return;
		}
		if ( uiAccount.numWeapons + bg_robots[type].numSlots > MAX_ACCOUNT_WEAPONS ) {
			Q_strncpyz( hangarMenuInfo.message, "The weapon store is full", sizeof( hangarMenuInfo.message ) );
			return;
		}
		if ( !Hangar_Spend( 0, Hangar_RobotPrice( type ) ) ) {
			return;
		}
		result = UI_AccountTakeRobot( type );
		if ( result == 1 ) {
			uiAccount.robots[uiAccount.numRobots - 1].paid = Hangar_RobotPrice( type );
		} else if ( result == 2 ) {
			uiAccount.stored[uiAccount.numStored - 1].paid = Hangar_RobotPrice( type );
		}
		if ( result == 1 ) {
			hangarMenuInfo.selected = uiAccount.numRobots - 1;
			hangarMenuInfo.selectedSlot = 0;
			Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s is in bay %i",
				bg_robots[type].title, hangarMenuInfo.selected + 1 );
		} else if ( result == 2 ) {
			Com_sprintf( hangarMenuInfo.message, sizeof( hangarMenuInfo.message ), "%s went to the storage",
				bg_robots[type].title );
		}
		UI_AccountSave();
		UI_AccountUpdate();
	}
}


/*
=================
Hangar_Event
=================
*/
static void Hangar_Event( void *ptr, int event ) {
	int		id;

	if ( event != QM_ACTIVATED ) {
		return;
	}
	id = ( (menucommon_s *)ptr )->id;
	hangarMenuInfo.message[0] = 0;
	if ( id >= ID_BAY0 && id < ID_BAY0 + MAX_BAYS ) {
		hangarMenuInfo.selected = id - ID_BAY0;
		if ( hangarMenuInfo.selected > uiAccount.numRobots ) {
			hangarMenuInfo.selected = uiAccount.numRobots;		// the first empty bay sells
		}
		hangarMenuInfo.selectedSlot = 0;
		if ( hangarMenuInfo.strip == STRIP_WEAPONS ) {
			hangarMenuInfo.strip = STRIP_NONE;		// storage and shop stay open: a bay is where a robot goes
		}
		return;
	}
	if ( id >= ID_SLOT0 && id < ID_SLOT0 + ROBOT_MAX_SLOTS ) {
		hangarMenuInfo.selectedSlot = id - ID_SLOT0;
		return;		// an open weapon list follows the slot
	}
	if ( id >= ID_CARD0 && id < ID_CARD0 + MAX_CARDS ) {
		Hangar_CardChosen( id - ID_CARD0 );
		return;
	}
	switch ( id ) {
	case ID_AUTOROTATE:
		trap_Cvar_SetValue( "ui_hangarAutoRotate", !trap_Cvar_VariableValue( "ui_hangarAutoRotate" ) );
		break;
	case ID_RESETVIEW:
		hangarMenuInfo.previewYaw = 150;
		hangarMenuInfo.previewPitch = 0;
		hangarMenuInfo.previewRoll = 0;
		hangarMenuInfo.previewZoom = 1;
		hangarMenuInfo.previewPanX = hangarMenuInfo.previewPanY = 0;
		hangarMenuInfo.lightYaw = LIGHT_DEFAULT_YAW;
		hangarMenuInfo.lightPitch = LIGHT_DEFAULT_PITCH;
		break;
	case ID_LIGHT:
		trap_Cvar_SetValue( "ui_hangarLight", !trap_Cvar_VariableValue( "ui_hangarLight" ) );
		break;
	case ID_WEAPONS_SHOWN:
		trap_Cvar_SetValue( "ui_hangarNoWeapons", !trap_Cvar_VariableValue( "ui_hangarNoWeapons" ) );
		break;
	case ID_VIEW_WEAPON:
		hangarMenuInfo.weaponView = !hangarMenuInfo.weaponView;
		break;
	case ID_PAINT:
		Hangar_ChangePaint();
		break;
	case ID_UPGRADE_ROBOT:
		Hangar_UpgradeRobot();
		break;
	case ID_UPGRADE_WEAPON:
		Hangar_UpgradeWeapon();
		break;
	case ID_CHANGE_WEAPON:
		hangarMenuInfo.strip = hangarMenuInfo.strip == STRIP_WEAPONS ? STRIP_NONE : STRIP_WEAPONS;
		break;
	case ID_STORAGE:
		hangarMenuInfo.strip = hangarMenuInfo.strip == STRIP_STORAGE ? STRIP_NONE : STRIP_STORAGE;
		break;
	case ID_SHOP:
		hangarMenuInfo.strip = hangarMenuInfo.strip == STRIP_SHOP ? STRIP_NONE : STRIP_SHOP;
		break;
	case ID_CHOOSE_BACK:
		hangarMenuInfo.strip = STRIP_NONE;
		break;
	case ID_STRIP_PREV:
		if ( hangarMenuInfo.stripOffset >= MAX_CARDS ) {
			hangarMenuInfo.stripOffset -= MAX_CARDS;
		}
		break;
	case ID_STRIP_NEXT:
		if ( hangarMenuInfo.stripOffset + MAX_CARDS < Hangar_StripTotal() ) {
			hangarMenuInfo.stripOffset += MAX_CARDS;
		}
		break;
	case ID_STORAGE_ROBOTS:
		Hangar_SetSection( SECTION_ROBOTS );
		break;
	case ID_STORAGE_WEAPONS:
		Hangar_SetSection( SECTION_WEAPONS );
		break;
	case ID_CHANGE_ROBOT:
		// the robots of the storage; again - closed
		if ( hangarMenuInfo.strip == STRIP_STORAGE && hangarMenuInfo.storageSection == SECTION_ROBOTS ) {
			hangarMenuInfo.strip = STRIP_NONE;
		} else {
			hangarMenuInfo.strip = STRIP_STORAGE;
			hangarMenuInfo.storageSection = SECTION_ROBOTS;
		}
		break;
	case ID_BUY:
		Hangar_Buy();
		break;
	case ID_SELL_ROBOT:
		Hangar_Sell( qfalse );
		break;
	case ID_SELL_WEAPON:
		Hangar_Sell( qtrue );
		break;
	case ID_SHOP_PREV:
		hangarMenuInfo.shopType = ( hangarMenuInfo.shopType + ROBOT_COUNT - 1 ) % ROBOT_COUNT;
		break;
	case ID_SHOP_NEXT:
		hangarMenuInfo.shopType = ( hangarMenuInfo.shopType + 1 ) % ROBOT_COUNT;
		break;
	case ID_BACK:
		UI_PopMenu();
		break;
	}
}


/*
=================
UI_Hangar_Cache
=================
*/
void UI_Hangar_Cache( void ) {
	int		index;

	trap_R_RegisterShaderNoMip( ART_BACKGROUND );
	trap_R_RegisterShaderNoMip( ART_BAY );
	trap_R_RegisterShaderNoMip( ART_BAY_SELECTED );
	for ( index = 0; index < RWEAPON_COUNT; index++ ) {
		trap_R_RegisterModel( va( "models/robotweapons/%s.md3", bg_robotWeapons[index].id ) );
	}
}


/*
=================
Hangar_InitButton
=================
*/
static void Hangar_InitButton( hangarButton_t *button, int id, int x, int y, int width, int height ) {
	menubitmap_s	*item = &button->item;

	item->generic.type		= MTYPE_BITMAP;
	item->generic.flags		= QMF_NODEFAULTINIT;
	item->generic.id		= id;
	item->generic.callback	= Hangar_Event;
	item->generic.ownerdraw	= Hangar_DrawButton;
	item->generic.x			= x;
	item->generic.y			= y;
	item->width				= width;
	item->height			= height;
	item->generic.left		= x;
	item->generic.top		= y;
	item->generic.right		= x + width;
	item->generic.bottom	= y + height;
	button->enabled			= qtrue;
	Menu_AddItem( &hangarMenuInfo.menu, item );
}


/*
=================
Hangar_Init
=================
*/
static void Hangar_Init( void ) {
	int		index, buttonX, buttonW;

	memset( &hangarMenuInfo, 0, sizeof( hangarMenuInfo ) );
	hangarMenuInfo.menu.fullscreen = qtrue;
	hangarMenuInfo.menu.wrapAround = qtrue;
	hangarMenuInfo.menu.draw = Hangar_Draw;
	hangarMenuInfo.menu.key = Hangar_Key;

	UI_Hangar_Cache();
	hangarMenuInfo.backgroundShader = trap_R_RegisterShaderNoMip( ART_BACKGROUND );
	hangarMenuInfo.bayShader = trap_R_RegisterShaderNoMip( ART_BAY );
	hangarMenuInfo.baySelectedShader = trap_R_RegisterShaderNoMip( ART_BAY_SELECTED );
	for ( index = 0; index < RWEAPON_COUNT; index++ ) {
		hangarMenuInfo.weaponModels[index] = trap_R_RegisterModel( va( "models/robotweapons/%s.md3", bg_robotWeapons[index].id ) );
	}

	for ( index = 0; index < MAX_BAYS; index++ ) {
		hangarMenuInfo.loadedType[index] = -1;
	}
	for ( index = 0; index < MAX_CARDS; index++ ) {
		hangarMenuInfo.storedLoaded[index] = -1;
	}
	hangarMenuInfo.shopLoaded = -1;
	hangarMenuInfo.shopType = ROBOT_STRIZH;
	UI_AccountUpdate();
	Hangar_SyncModels();
	hangarMenuInfo.previewYaw = 150;
	hangarMenuInfo.previewZoom = 1;

	hangarMenuInfo.preview.generic.type		= MTYPE_BITMAP;
	hangarMenuInfo.preview.generic.flags	= QMF_INACTIVE;
	hangarMenuInfo.preview.generic.ownerdraw = Hangar_DrawPreview;
	hangarMenuInfo.preview.generic.x		= PREVIEW_X;
	hangarMenuInfo.preview.generic.y		= PREVIEW_Y;
	hangarMenuInfo.preview.width			= PREVIEW_W;
	hangarMenuInfo.preview.height			= PREVIEW_H;
	Menu_AddItem( &hangarMenuInfo.menu, &hangarMenuInfo.preview );

	hangarMenuInfo.stripFrame.generic.type		= MTYPE_BITMAP;
	hangarMenuInfo.stripFrame.generic.flags		= QMF_INACTIVE;
	hangarMenuInfo.stripFrame.generic.ownerdraw	= Hangar_DrawStripFrame;
	hangarMenuInfo.stripFrame.generic.x			= STRIP_X;
	hangarMenuInfo.stripFrame.generic.y			= STRIP_Y;
	hangarMenuInfo.stripFrame.width				= STRIP_W;
	hangarMenuInfo.stripFrame.height			= STRIP_H;
	Menu_AddItem( &hangarMenuInfo.menu, &hangarMenuInfo.stripFrame );

	for ( index = 0; index < MAX_BAYS; index++ ) {
		hangarMenuInfo.bays[index].generic.type		= MTYPE_BITMAP;
		hangarMenuInfo.bays[index].generic.flags	= QMF_LEFT_JUSTIFY | QMF_NODEFAULTINIT;
		hangarMenuInfo.bays[index].generic.id		= ID_BAY0 + index;
		hangarMenuInfo.bays[index].generic.callback	= Hangar_Event;
		hangarMenuInfo.bays[index].generic.ownerdraw = Hangar_DrawBay;
		hangarMenuInfo.bays[index].generic.x		= BAYS_X + index * ( BAY_W + BAY_GAP );
		hangarMenuInfo.bays[index].generic.y		= BAY_Y;
		hangarMenuInfo.bays[index].width			= BAY_W;
		hangarMenuInfo.bays[index].height			= BAY_H;
		hangarMenuInfo.bays[index].generic.left		= hangarMenuInfo.bays[index].generic.x;
		hangarMenuInfo.bays[index].generic.top		= hangarMenuInfo.bays[index].generic.y;
		hangarMenuInfo.bays[index].generic.right	= hangarMenuInfo.bays[index].generic.x + BAY_W;
		hangarMenuInfo.bays[index].generic.bottom	= hangarMenuInfo.bays[index].generic.y + BAY_H;
		Menu_AddItem( &hangarMenuInfo.menu, &hangarMenuInfo.bays[index] );
	}

	// the panel: slots, actions, weapon list, shop (rows are set by Hangar_UpdateButtons)
	buttonX = PANEL_X + PANEL_PAD;
	buttonW = PANEL_W - 2 * PANEL_PAD;
	for ( index = 0; index < ROBOT_MAX_SLOTS; index++ ) {
		Hangar_InitButton( &hangarMenuInfo.slots[index], ID_SLOT0 + index, buttonX, SLOTS_Y + index * 53, buttonW, 50 );
	}
	// WALKER 02.12.2026: UPGRADE of the robot and CHANGE of the weapon leave room for SELL
	// 03.12.2026: UPGRADE of the robot the whole width, CHANGE and SELL under it (as the weapons have)
	Hangar_InitButton( &hangarMenuInfo.upgradeRobot, ID_UPGRADE_ROBOT, buttonX, ROBOT_BUTTON_Y, buttonW, BUTTON2_H );
	Hangar_InitButton( &hangarMenuInfo.changeRobot, ID_CHANGE_ROBOT, buttonX, ROBOT_CHANGE_Y, buttonW - SELL_W - 3, BUTTON_H );
	Hangar_InitButton( &hangarMenuInfo.sellRobot, ID_SELL_ROBOT, buttonX + buttonW - SELL_W, ROBOT_CHANGE_Y, SELL_W, BUTTON_H );
	Hangar_InitButton( &hangarMenuInfo.upgradeWeapon, ID_UPGRADE_WEAPON, buttonX, SLOTS_Y, buttonW, BUTTON2_H );
	Hangar_InitButton( &hangarMenuInfo.changeWeapon, ID_CHANGE_WEAPON, buttonX, SLOTS_Y, buttonW - SELL_W - 3, BUTTON_H );
	Hangar_InitButton( &hangarMenuInfo.sellWeapon, ID_SELL_WEAPON, buttonX + buttonW - SELL_W, SLOTS_Y, SELL_W, BUTTON_H );
	Hangar_InitButton( &hangarMenuInfo.shopPrev, ID_SHOP_PREV, buttonX, ROBOT_BUTTON_Y, 16, BUTTON2_H );
	Hangar_InitButton( &hangarMenuInfo.buy, ID_BUY, buttonX + 19, ROBOT_BUTTON_Y, buttonW - 38, BUTTON2_H );
	Hangar_InitButton( &hangarMenuInfo.shopNext, ID_SHOP_NEXT, buttonX + buttonW - 16, ROBOT_BUTTON_Y, 16, BUTTON2_H );

	// WALKER 30.11.2026: the list of cards over the preview (weapons, storage, shop) and the
	// STORAGE and SHOP buttons under the panels
	for ( index = 0; index < MAX_CARDS; index++ ) {
		Hangar_InitButton( &hangarMenuInfo.cards[index], ID_CARD0 + index, STRIP_X + 4 + index * ( CARD_W + CARD_GAP ),
			CARDS_Y, CARD_W, CARD_HEIGHT );
		hangarMenuInfo.cards[index].item.generic.ownerdraw = Hangar_DrawCard;
	}
	Hangar_InitButton( &hangarMenuInfo.stripClose, ID_CHOOSE_BACK, STRIP_X + STRIP_W - 20, STRIP_Y + 3, 16, 12 );
	Hangar_InitButton( &hangarMenuInfo.stripPrev, ID_STRIP_PREV, STRIP_X + STRIP_W - 58, STRIP_Y + 3, 16, 12 );
	Hangar_InitButton( &hangarMenuInfo.stripNext, ID_STRIP_NEXT, STRIP_X + STRIP_W - 39, STRIP_Y + 3, 16, 12 );
	Hangar_InitButton( &hangarMenuInfo.storageRobots, ID_STORAGE_ROBOTS, TAB_X, STRIP_Y + 3, TAB_ROBOTS_W, 12 );
	Hangar_InitButton( &hangarMenuInfo.storageWeapons, ID_STORAGE_WEAPONS, TAB_X + TAB_ROBOTS_W + 4, STRIP_Y + 3, TAB_WEAPONS_W, 12 );
	Hangar_InitButton( &hangarMenuInfo.storage, ID_STORAGE, PANEL_X, BAY_Y, PANEL_W, STORE_BUTTON_H );
	Hangar_InitButton( &hangarMenuInfo.shop, ID_SHOP, PANEL_X, BAY_Y + BAY_H - STORE_BUTTON_H, PANEL_W, STORE_BUTTON_H );

	// preview controls (03.12.2026): a column at the left of the preview, under the light panel
	Hangar_InitButton( &hangarMenuInfo.autoRotate, ID_AUTOROTATE, CONTROLS_X, CONTROLS_Y, CONTROL_W, CONTROL_H );
	Hangar_InitButton( &hangarMenuInfo.resetView, ID_RESETVIEW, CONTROLS_X, CONTROLS_Y + CONTROL_STEP, CONTROL_W, CONTROL_H );
	Hangar_SetButton( &hangarMenuInfo.resetView, "RESET VIEW", "", qtrue );
	Hangar_InitButton( &hangarMenuInfo.light, ID_LIGHT, CONTROLS_X, CONTROLS_Y + 2 * CONTROL_STEP, CONTROL_W, CONTROL_H );
	// WALKER 30.11.2026: the robot without its weapons, the weapon of the slot alone
	Hangar_InitButton( &hangarMenuInfo.weaponsShown, ID_WEAPONS_SHOWN, CONTROLS_X, CONTROLS_Y + 3 * CONTROL_STEP, CONTROL_W, CONTROL_H );
	Hangar_InitButton( &hangarMenuInfo.viewWeapon, ID_VIEW_WEAPON, CONTROLS_X, CONTROLS_Y + 4 * CONTROL_STEP, CONTROL_W, CONTROL_H );
	// WALKER 01.12.2026: the paint of the robot (round through those it has); 03.12.2026: in the
	// top right corner of the preview, over the colour panel
	Hangar_InitButton( &hangarMenuInfo.paint, ID_PAINT, PAINT_X, PAINT_Y, PAINT_W, CONTROL_H );
	hangarMenuInfo.lightYaw = LIGHT_DEFAULT_YAW;
	hangarMenuInfo.lightPitch = LIGHT_DEFAULT_PITCH;

	Hangar_InitButton( &hangarMenuInfo.back, ID_BACK, BACK_X, BAY_Y + ( BAY_H - 24 ) / 2, CARD_W, 24 );
	Hangar_SetButton( &hangarMenuInfo.back, "BACK", "", qtrue );
	Hangar_UpdateButtons();
}


/*
=================
UI_HangarMenu
=================
*/
void UI_HangarMenu( void ) {
	if ( !uiAccount.loaded ) {
		UI_AccountMenu();
		return;
	}
	Hangar_Init();
	UI_PushMenu( &hangarMenuInfo.menu );
	Menu_SetCursorToItem( &hangarMenuInfo.menu, &hangarMenuInfo.bays[0] );
}
