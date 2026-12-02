/*
===========================================================================
WALKER: robots and their weapons (see bg_robots.h).

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "q_shared.h"
#include "bg_public.h"
#include "bg_robots.h"

const char *bg_weaponClassNames[WCLASS_COUNT] = { "LIGHT", "MEDIUM", "HEAVY" };

// slot mounts (tag_weapon1.. of the models): forward, left, up from the eye (the view
// height 26 above the origin); the shot starts at the mount + the weapon length forward
float	bg_unitsPerMetre = ROBOT_DEFAULT_UNITS_PER_METRE;
float	bg_damageScale = ROBOT_DEFAULT_DAMAGE_SCALE;

// the limits keep a mistyped cvar from breaking the game
void BG_SetTuning( float unitsPerMetre, float damageScale ) {
	bg_unitsPerMetre = unitsPerMetre < 1 ? ROBOT_DEFAULT_UNITS_PER_METRE : ( unitsPerMetre > 20 ? 20 : unitsPerMetre );
	bg_damageScale = damageScale <= 0 ? ROBOT_DEFAULT_DAMAGE_SCALE : ( damageScale > 10 ? 10 : damageScale );
}

robotInfo_t bg_robots[ROBOT_COUNT] = {
	{ "k7", "K7", "Medium walker, two light mounts", "walker",
		65000, 40, 6000, 40, 3000,
		2, { WCLASS_LIGHT, WCLASS_LIGHT, 0 }, { RWEAPON_OSA, RWEAPON_OSA, -1 },
		{ { -6, -19.5f, -10.5f }, { -6, 19.5f, -10.5f }, { 0, 0, 0 } }, ABILITY_NONE },
	// 02.12.2026: one light mount (was medium TOPOR + light OSA): the fast scout, the user's
	// call; the slot is tag_weapon1 (where TOPOR was), old accounts move OSA there (ui_account.c)
	{ "strizh", "STRIZH", "Light scout, strong shield", "strizh",
		38000, 0, 12000, 60, 6000,
		1, { WCLASS_LIGHT, 0, 0 }, { RWEAPON_OSA, -1, -1 },
		// 29.11.2026: the hull x1.35 and lower (hip_z -4.9, torso_z 1, tags x1.35, make_robots.py):
		// tag (2.03, -17.55, 11.48) + 1 - 4.9 - the eye 26
		{ { 2.03f, -17.55f, -18.42f }, { 0, 0, 0 }, { 0, 0, 0 } },
		ABILITY_DASH },		// 02.12.2026: the dash on the space key
	{ "molot", "MOLOT", "Heavy assault, thick armor", "molot",
		125000, 150, 0, 26, 9000,
		1, { WCLASS_HEAVY, 0, 0 }, { RWEAPON_TARAN, -1, -1 },
		// 29.11.2026: the pelvis 6 higher (hip_z 2, make_robots.py: the knee lay on the ground)
		{ { 0, -16, 2.5f }, { 0, 0, 0 }, { 0, 0, 0 } }, ABILITY_NONE },
	// blockout of a new robot (28.11.2026): the characteristics of K7 for now, the slots on
	// the sides of the torso (tag_weapon1/2 of models/players/mech)
	{ "mech", "MECH", "New walker, blockout for testing", "mech",
		65000, 40, 6000, 40, 3000,
		2, { WCLASS_LIGHT, WCLASS_LIGHT, 0 }, { RWEAPON_OSA, RWEAPON_OSA, -1 },
		{ { -1.4f, -6.4f, -17.1f }, { -1.4f, 6.4f, -17.1f }, { 0, 0, 0 } }, ABILITY_NONE },
};

// WALKER 02.12.2026: the abilities of the space key (bg_robots.h robotAbility_t).
// The dash: x3 speed for 1 s, 3 charges, each back in 8 s (the user's numbers)
abilityInfo_t bg_abilities[ABILITY_COUNT] = {
	{ "none",	"",		0,	0,		0,		1.0f },
	{ "dash",	"DASH",	3,	1000,	8000,	3.0f },
};

// damage and structure are real values: the game divides them by ROBOT_HEALTH_SCALE
// 30.11.2026: descriptions "type, class"; the last two columns - magazine (shots) and
// reload of an empty one (msec)
robotWeaponInfo_t bg_robotWeapons[RWEAPON_COUNT] = {
	{ "osa",	"OSA",		"Rotary machine gun, light weapon",	WCLASS_LIGHT,	WFIRE_BULLET,	290,	125,	450,	0,	0,		300,	1200,	16,	60,	3000 },
	// 01.12.2026: SHMEL fires a salvo of 6 rockets (WFIRE_SALVO): the damage is per salvo, the
	// magazine is one salvo; 5600 per 300 + 4000 msec keeps the damage per second of the old
	// 4 shells of 2600 (1300 in the balance screen); the rockets fly at 500 m/s (were 1400):
	// the flight over the whole range takes a second, it can be seen
	{ "shmel",	"SHMEL",	"Rocket pod, light weapon",			WCLASS_LIGHT,	WFIRE_SALVO,	5600,	300,	500,	60,	500,	0,		1800,	10,	1,	4000 },
	{ "topor",	"TOPOR",	"Autocannon, medium weapon",		WCLASS_MEDIUM,	WFIRE_BULLET,	500,	333,	700,	0,	0,		150,	2500,	22,	24,	4000 },
	{ "iskra",	"ISKRA",	"Plasma gun, medium weapon",		WCLASS_MEDIUM,	WFIRE_PLASMA,	700,	400,	600,	50,	1800,	0,		3000,	20,	15,	4000 },
	{ "taran",	"TARAN",	"Cannon, heavy weapon",				WCLASS_HEAVY,	WFIRE_SHELL,	9000,	2000,	750,	90,	2400,	0,		4500,	33,	4,	6000 },
	{ "kopyo",	"KOPYO",	"Railgun, heavy weapon",			WCLASS_HEAVY,	WFIRE_RAIL,		13000,	3333,	1000,	0,	0,		0,		6000,	33,	3,	7000 },
};

// seconds and development points from level to level + 1 (from 10 minutes to 24 hours)
static const int upgradeTime[ROBOT_LEVELS - 1] = {
	600, 1000, 1600, 2700, 4400, 7200, 12000, 19800, 32400, 53400, 86400
};
static const int upgradeCost[ROBOT_LEVELS - 1] = {
	60, 180, 350, 550, 790, 1050, 1350, 1670, 2010, 2380, 2770
};
// share of the robot upgrade cost for a weapon of each class, percent
static const int weaponCostShare[WCLASS_COUNT] = { 50, 67, 85 };

static int ClampLevel( int level, int maximum ) {
	return level < 1 ? 1 : ( level > maximum ? maximum : level );
}

int BG_RobotByName( const char *id ) {
	int		index;

	for ( index = 0; index < ROBOT_COUNT; index++ ) {
		if ( !Q_stricmp( id, bg_robots[index].id ) ) {
			return index;
		}
	}
	return -1;
}

int BG_WeaponByName( const char *id ) {
	int		index;

	for ( index = 0; index < RWEAPON_COUNT; index++ ) {
		if ( !Q_stricmp( id, bg_robotWeapons[index].id ) ) {
			return index;
		}
	}
	return -1;
}

/*
=================
BG_RobotParseList

robots of a player from the walker_robots string ("k7.3:osa.2:osa.1,molot.1:taran.1");
unknown robots are skipped, a weapon of another class leaves the slot empty
=================
*/
static void BG_ParseBattleWeapon( battleWeapon_t *weapon, const char *text ) {
	char	name[32];
	char	*dot;

	weapon->type = -1;
	weapon->level = 1;
	Q_strncpyz( name, text, sizeof( name ) );
	dot = strchr( name, '.' );
	if ( dot ) {
		*dot = 0;
		weapon->level = atoi( dot + 1 );
	}
	weapon->type = BG_WeaponByName( name );
	if ( weapon->level < 1 || weapon->level > WEAPON_LEVELS ) {
		weapon->level = 1;
	}
}

const char *bg_robotPaints[ROBOT_PAINTS] = { "default", "color", "desert", "urban" };
const char *bg_robotPaintTitles[ROBOT_PAINTS] = { "BASE", "COLOR", "DESERT", "URBAN" };

// the first colour of the COLOR paint: near the robot's base paint
int BG_RobotDefaultColor( int type ) {
	switch ( type ) {
	case ROBOT_STRIZH:
		return 0x5a5e62;
	case ROBOT_MOLOT:
		return 0x6e7650;
	default:
		return 0x5f6b3c;
	}
}

int BG_ParseColor( const char *text ) {
	int		value = 0, index;

	for ( index = 0; index < 6; index++ ) {
		char	digit = text[index];

		value <<= 4;
		if ( digit >= '0' && digit <= '9' ) {
			value |= digit - '0';
		} else if ( digit >= 'a' && digit <= 'f' ) {
			value |= digit - 'a' + 10;
		} else if ( digit >= 'A' && digit <= 'F' ) {
			value |= digit - 'A' + 10;
		} else {
			return -1;
		}
	}
	return text[6] ? -1 : value;
}

void BG_ColorString( int color, char *text ) {
	static const char	digits[] = "0123456789abcdef";
	int					index;

	for ( index = 0; index < 6; index++ ) {
		text[index] = digits[( color >> ( 20 - 4 * index ) ) & 15];
	}
	text[6] = 0;
}

// a paint name ("desert") or a colour ("ff8020" - the COLOR paint)
void BG_RobotParsePaint( const char *token, int type, int *paint, int *color ) {
	int		value = BG_ParseColor( token );

	*color = BG_RobotDefaultColor( type );
	if ( value >= 0 ) {
		*paint = ROBOT_PAINT_COLOR;
		*color = value;
		return;
	}
	*paint = BG_RobotPaintByName( token );
}

int BG_RobotPaintByName( const char *name ) {
	int		index;

	for ( index = 0; index < ROBOT_PAINTS; index++ ) {
		if ( !Q_stricmp( name, bg_robotPaints[index] ) ) {
			return index;
		}
	}
	return 0;
}

int BG_RobotParseList( const char *list, battleRobot_t *robots, int maxRobots ) {
	char	entry[128];
	int		length, count = 0;

	while ( *list && count < maxRobots ) {
		battleRobot_t	*robot = &robots[count];
		char			*part, *next, *dot;
		int				type, slot;

		for ( length = 0; list[length] && list[length] != ','; length++ ) {
		}
		Q_strncpyz( entry, list, length + 1 < (int)sizeof( entry ) ? length + 1 : sizeof( entry ) );
		list += length;
		if ( *list == ',' ) {
			list++;
		}
		next = strchr( entry, ':' );
		if ( next ) {
			*next++ = 0;
		}
		dot = strchr( entry, '.' );
		if ( !dot ) {
			continue;
		}
		*dot = 0;
		type = BG_RobotByName( entry );
		if ( type < 0 ) {
			continue;
		}
		robot->type = type;
		robot->level = atoi( dot + 1 );
		// the paint after the level (01.12.2026): "k7.3/desert", any colour "k7.3/ff8020"
		{
			char	*slash = strchr( dot + 1, '/' );

			robot->paint = 0;
			robot->color = BG_RobotDefaultColor( type );
			if ( slash ) {
				BG_RobotParsePaint( slash + 1, type, &robot->paint, &robot->color );
			}
		}
		if ( robot->level < 1 || robot->level > ROBOT_LEVELS ) {
			robot->level = 1;
		}
		for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
			robot->weapons[slot].type = -1;
			robot->weapons[slot].level = 1;
			if ( !next ) {
				continue;
			}
			part = next;
			next = strchr( part, ':' );
			if ( next ) {
				*next++ = 0;
			}
			BG_ParseBattleWeapon( &robot->weapons[slot], part );
			if ( robot->weapons[slot].type >= 0 && !BG_WeaponFits( type, slot, robot->weapons[slot].type ) ) {
				robot->weapons[slot].type = -1;		// a weapon of another class
			}
		}
		count++;
	}
	return count;
}


int BG_RobotByModel( const char *model ) {
	int		index, length;

	for ( index = 0; index < ROBOT_COUNT; index++ ) {
		length = strlen( bg_robots[index].model );
		if ( !Q_stricmpn( model, bg_robots[index].model, length ) && ( model[length] == 0 || model[length] == '/' ) ) {
			return index;
		}
	}
	return ROBOT_K7;
}

// characteristics grow by a share of the level 1 value per level
static int Grow( int base, int level, int percentPerLevel ) {
	return base + base * percentPerLevel * ( level - 1 ) / 100;
}

int BG_RobotStructure( int type, int level ) {
	return Grow( bg_robots[type].structure, ClampLevel( level, ROBOT_LEVELS ), 8 );
}

int BG_RobotArmor( int type, int level ) {
	return Grow( bg_robots[type].armor, ClampLevel( level, ROBOT_LEVELS ), 8 );
}

int BG_ArmorHit( int damage, int armor ) {
	int		passed = damage - armor;
	return passed > damage / ARMOR_MIN_PASS ? passed : damage / ARMOR_MIN_PASS;
}

int BG_RobotShield( int type, int level ) {
	return Grow( bg_robots[type].shield, ClampLevel( level, ROBOT_LEVELS ), 8 );
}

int BG_RobotSpeed( int type, int level ) {
	return Grow( bg_robots[type].speed * 10, ClampLevel( level, ROBOT_LEVELS ), 1 ) / 10;
}

int BG_WeaponDamage( int weapon, int level ) {
	// +8 % a level, and +3 % a level that were the rate of fire before 28.11.2026 (see below)
	int		rateShare = 100 + 3 * ( ClampLevel( level, WEAPON_LEVELS ) - 1 );

	return Grow( bg_robotWeapons[weapon].damage, ClampLevel( level, WEAPON_LEVELS ), 8 ) * bg_damageScale * rateShare / 100;
}

int BG_WeaponInterval( int weapon, int level ) {
	// WALKER (28.11.2026): the same at every level: the level gives damage instead of the
	// rate of fire (the damage per second is the same), so two guns of one type fire
	// together; with 3 % a level they drifted apart and the shots were heard double
	return bg_robotWeapons[weapon].interval;
}

/*
=================
BG_WeaponFireStep

WALKER (30.11.2026): one command of msec for the weapon in a slot: the magazine, the
reload and the time to the next shot (SLOT_AMMO, SLOT_RELOAD, SLOT_TIME of the player
state). The server (G_RobotFire) and the cgame (CG_PredictOwnShots, from the snapshot)
run the same steps on the same commands. Returns the shots fired; offsets[] - when each
was due, msec before the end of the command (<= 0).

An empty magazine reloads for the whole reload time; without firing for
WEAPON_IDLE_RELOAD a part magazine reloads for its share. While reloading the weapon
does not fire.
=================
*/
int BG_WeaponReloadLength( int weapon, int ammo ) {
	const robotWeaponInfo_t	*info = &bg_robotWeapons[weapon];
	int		clip = info->clip > 0 ? info->clip : 1;
	int		missing = clip - ( ammo < 0 ? 0 : ammo );

	if ( missing <= 0 ) {
		return 0;
	}
	return info->reload * missing / clip + 1;
}

int BG_WeaponFireStep( int *ammo, int *reload, int *time, int weapon, int msec, qboolean attacking, int *offsets, int maxOffsets ) {
	const robotWeaponInfo_t	*info = &bg_robotWeapons[weapon];
	int		interval = info->interval > 10 ? info->interval : 10;
	int		clip = info->clip > 0 ? info->clip : 1;
	int		shots = 0;

	if ( *ammo > clip ) {
		*ammo = clip;		// the balance made the magazine smaller
	}
	if ( *time > 0 ) {
		*time -= msec;
	}
	if ( *reload > 0 ) {
		*reload -= msec;
		if ( *reload > 0 ) {
			if ( *time < 0 ) {
				*time = 0;
			}
			return 0;
		}
		*ammo = clip;
		*reload = 0;
	}
	if ( !attacking ) {
		if ( *time < 0 ) {
			*time = 0;
		}
		if ( *ammo < clip ) {
			*reload -= msec;		// minus the time without firing
			if ( *reload <= -WEAPON_IDLE_RELOAD ) {
				*reload = BG_WeaponReloadLength( weapon, *ammo );
			}
		} else {
			*reload = 0;
		}
		return 0;
	}
	*reload = 0;
	while ( *time <= 0 && *ammo > 0 ) {
		if ( shots < maxOffsets ) {
			offsets[shots] = *time;
		}
		shots++;
		( *ammo )--;
		*time += interval;
	}
	if ( *ammo <= 0 ) {
		*reload = BG_WeaponReloadLength( weapon, 0 );
		if ( *time < 0 ) {
			*time = 0;
		}
	}
	return shots;
}

float BG_WeaponFireShare( int weapon ) {
	const robotWeaponInfo_t	*info = &bg_robotWeapons[weapon];
	float	firing = (float)( info->clip > 0 ? info->clip : 1 ) * ( info->interval > 10 ? info->interval : 10 );

	return firing / ( firing + ( info->reload > 0 ? info->reload : 0 ) );
}

qboolean BG_WeaponFits( int robot, int slot, int weapon ) {
	if ( robot < 0 || robot >= ROBOT_COUNT || weapon < 0 || weapon >= RWEAPON_COUNT ) {
		return qfalse;
	}
	if ( slot < 0 || slot >= bg_robots[robot].numSlots ) {
		return qfalse;
	}
	return bg_robots[robot].slotClass[slot] == bg_robotWeapons[weapon].weaponClass;
}

int BG_RobotUpgradeCost( int level ) {
	return upgradeCost[ClampLevel( level, ROBOT_LEVELS - 1 ) - 1];
}

int BG_WeaponUpgradeCost( int weapon, int level ) {
	return upgradeCost[ClampLevel( level, WEAPON_LEVELS - 1 ) - 1] * weaponCostShare[bg_robotWeapons[weapon].weaponClass] / 100;
}

int BG_UpgradeTime( int level ) {
	return upgradeTime[ClampLevel( level, ROBOT_LEVELS - 1 ) - 1];
}

int BG_SpeedUpCost( int secondsLeft ) {
	// one unit of currency for each minute left
	return secondsLeft <= 0 ? 0 : ( secondsLeft + 59 ) / 60;
}

int BG_PlayerLevelXP( int level ) {
	return 400 * ( level < 1 ? 1 : level );
}


/*
===========================================================================
WALKER: balance for tests (see bg_robots.h)
===========================================================================
*/

// the syscalls of the module this file is built into (game, cgame and ui have the same ones)
void	trap_Cvar_Register( vmCvar_t *vmCvar, const char *varName, const char *defaultValue, int flags );
void	trap_Cvar_Update( vmCvar_t *vmCvar );

const balanceParam_t bg_robotParams[RPARAM_COUNT] = {
	{ "STRUCTURE",		100,	10000000 },
	{ "ARMOR",			0,		100000 },
	{ "SHIELD",			0,		10000000 },
	{ "SPEED KM/H",		1,		500 },
	{ "PRICE",			0,		100000000 },
};

const balanceParam_t bg_weaponParams[WPARAM_COUNT] = {
	{ "DAMAGE",			0,		10000000 },
	{ "INTERVAL MS",	10,		60000 },		// the menu shows shots per second
	{ "RANGE M",		10,		20000 },
	{ "SPLASH",			0,		5000 },
	{ "SHELL SPEED",	50,		50000 },
	{ "SPREAD",			0,		10000 },
	{ "PRICE",			0,		100000000 },
	{ "MAGAZINE",		1,		1000 },
	{ "RELOAD MS",		0,		30000 },		// fits the 16 bits of the player state
};

static robotInfo_t			stockRobots[ROBOT_COUNT];
static robotWeaponInfo_t	stockWeapons[RWEAPON_COUNT];
static qboolean				stockSaved;
static vmCvar_t				balanceCvars[ROBOT_COUNT + RWEAPON_COUNT];
static int					balanceCounts[ROBOT_COUNT + RWEAPON_COUNT];

static void BG_SaveStock( void ) {
	if ( !stockSaved ) {
		memcpy( stockRobots, bg_robots, sizeof( stockRobots ) );
		memcpy( stockWeapons, bg_robotWeapons, sizeof( stockWeapons ) );
		stockSaved = qtrue;
	}
}

static int *BG_RobotField( robotInfo_t *info, int param ) {
	switch ( param ) {
	case RPARAM_STRUCTURE:	return &info->structure;
	case RPARAM_ARMOR:		return &info->armor;
	case RPARAM_SHIELD:		return &info->shield;
	case RPARAM_SPEED:		return &info->speed;
	default:				return &info->price;
	}
}

static int *BG_WeaponField( robotWeaponInfo_t *info, int param ) {
	switch ( param ) {
	case WPARAM_DAMAGE:				return &info->damage;
	case WPARAM_INTERVAL:			return &info->interval;
	case WPARAM_RANGE:				return &info->range;
	case WPARAM_SPLASH:				return &info->splashRadius;
	case WPARAM_PROJECTILE_SPEED:	return &info->projectileSpeed;
	case WPARAM_SPREAD:				return &info->spread;
	case WPARAM_CLIP:				return &info->clip;
	case WPARAM_RELOAD:				return &info->reload;
	default:						return &info->price;
	}
}

static int BG_ClampParam( const balanceParam_t *param, int value ) {
	return value < param->minimum ? param->minimum : ( value > param->maximum ? param->maximum : value );
}

int BG_RobotParam( int robot, int param, qboolean stock ) {
	BG_SaveStock();
	return *BG_RobotField( stock ? &stockRobots[robot] : &bg_robots[robot], param );
}

int BG_WeaponParam( int weapon, int param, qboolean stock ) {
	BG_SaveStock();
	return *BG_WeaponField( stock ? &stockWeapons[weapon] : &bg_robotWeapons[weapon], param );
}

qboolean BG_WeaponHasParam( int weapon, int param ) {
	int		fire = bg_robotWeapons[weapon].fire;

	switch ( param ) {
	case WPARAM_SPLASH:
	case WPARAM_PROJECTILE_SPEED:
		return fire == WFIRE_SHELL || fire == WFIRE_PLASMA || fire == WFIRE_SALVO;
	case WPARAM_SPREAD:
		return fire == WFIRE_BULLET;
	default:
		return qtrue;
	}
}

void BG_SetRobotParam( int robot, int param, int value ) {
	BG_SaveStock();
	*BG_RobotField( &bg_robots[robot], param ) = BG_ClampParam( &bg_robotParams[param], value );
}

void BG_SetWeaponParam( int weapon, int param, int value ) {
	BG_SaveStock();
	// a parameter this weapon does not use (shell speed of a machine gun) keeps its 0
	*BG_WeaponField( &bg_robotWeapons[weapon], param ) = BG_WeaponHasParam( weapon, param )
		? BG_ClampParam( &bg_weaponParams[param], value ) : value;
}

const char *BG_BalanceCvarName( qboolean weapon, int index ) {
	return va( "bal_%s", weapon ? bg_robotWeapons[index].id : bg_robots[index].id );
}

void BG_BalanceString( qboolean weapon, int index, char *buffer, int size ) {
	int		param, count = weapon ? WPARAM_COUNT : RPARAM_COUNT;
	qboolean changed = qfalse;

	buffer[0] = 0;
	for ( param = 0; param < count; param++ ) {
		int		value = weapon ? BG_WeaponParam( index, param, qfalse ) : BG_RobotParam( index, param, qfalse );
		int		stock = weapon ? BG_WeaponParam( index, param, qtrue ) : BG_RobotParam( index, param, qtrue );
		if ( value != stock ) {
			changed = qtrue;
		}
		Q_strcat( buffer, size, va( param ? " %i" : BALANCE_VERSION " %i", value ) );
	}
	if ( !changed ) {
		buffer[0] = 0;
	}
}

/*
=================
BG_BalanceParse

values of a robot or a weapon from its cvar, the stock ones for the missing
=================
*/
static void BG_BalanceParse( qboolean weapon, int index, const char *text ) {
	int		param, count = weapon ? WPARAM_COUNT : RPARAM_COUNT;
	char	*token;

	token = COM_ParseExt( (char **)&text, qfalse );
	if ( strcmp( token, BALANCE_VERSION ) ) {
		text = "";		// empty, or saved for an older stock balance: all stock
	}
	for ( param = 0; param < count; param++ ) {
		int		value;

		token = COM_ParseExt( (char **)&text, qfalse );
		value = token[0] ? atoi( token ) : ( weapon ? BG_WeaponParam( index, param, qtrue ) : BG_RobotParam( index, param, qtrue ) );
		if ( weapon ) {
			BG_SetWeaponParam( index, param, value );
		} else {
			BG_SetRobotParam( index, param, value );
		}
	}
}

void BG_BalanceRegister( int flags ) {
	int		index;

	BG_SaveStock();
	for ( index = 0; index < ROBOT_COUNT + RWEAPON_COUNT; index++ ) {
		qboolean	weapon = index >= ROBOT_COUNT;
		trap_Cvar_Register( &balanceCvars[index], BG_BalanceCvarName( weapon, weapon ? index - ROBOT_COUNT : index ), "", flags );
		balanceCounts[index] = -1;
	}
	BG_BalanceUpdate();
}

qboolean BG_BalanceUpdate( void ) {
	int		index;
	qboolean changed = qfalse;

	for ( index = 0; index < ROBOT_COUNT + RWEAPON_COUNT; index++ ) {
		qboolean	weapon = index >= ROBOT_COUNT;
		trap_Cvar_Update( &balanceCvars[index] );
		if ( balanceCvars[index].modificationCount != balanceCounts[index] ) {
			balanceCounts[index] = balanceCvars[index].modificationCount;
			BG_BalanceParse( weapon, weapon ? index - ROBOT_COUNT : index, balanceCvars[index].string );
			changed = qtrue;
		}
	}
	return changed;
}
