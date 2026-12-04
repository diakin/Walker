/*
===========================================================================
WALKER: robots and their weapons.

Shared by the game, cgame and ui modules: types of robots and weapons, their
characteristics by level, the cost and time of upgrades. The structure (health)
and shield inside the game are kept in tenths (ROBOT_HEALTH_SCALE): the 16 bit
fields of the player state hold up to 32767, a strong robot has over 100 000.

Weapons come in three classes (light, medium, heavy). A robot has slots of
given classes (K7: two light, STRIZH: one medium and one light, MOLOT: one
heavy); a weapon goes into a slot of its own class. Weapons are separate items
of the pilot (ui_account.c) with their own levels and move between robots.
All weapons of a robot fire together with the attack button, each at its own
rate (g_robots.c).

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/

#ifndef BG_ROBOTS_H
#define BG_ROBOTS_H

#define	ROBOT_LEVELS			12
#define	WEAPON_LEVELS			12
#define	ROBOT_HEALTH_SCALE		10		// structure and shield in the game: real value / 10
#define	ROBOT_HANGAR_SIZE		5		// bays of a hangar, robots a player takes into a battle
// scale of the world, units per metre: weapon ranges and shell speeds (metres, m/s in
// the tables) are multiplied by it, the target distance is divided by it. 5 on 27.11.2026
// (a robot of 60 units 12 m tall, as War Robots looks at the same distance), 4.5 after the
// first games: the numbers at the target came out a little small. Set by every module
// from g_unitsPerMetre (game: the cvar; cgame: serverinfo; ui: the cvar), keys + and -
// in the battle (cg_consolecmds.c wk_tune)
#define	ROBOT_DEFAULT_UNITS_PER_METRE	4.5f
extern float	bg_unitsPerMetre;
#define	ROBOT_UNITS_PER_METRE	bg_unitsPerMetre
// all weapon damage multiplied by it (BG_WeaponDamage); g_damageScale, Ctrl + and Ctrl -
#define	ROBOT_DEFAULT_DAMAGE_SCALE		1.7f
extern float	bg_damageScale;
void	BG_SetTuning( float unitsPerMetre, float damageScale );
#define	ROBOT_SPEED_UNITS		39.6f	// km/h that move a robot at g_speed units per second
										// (g_speed 55 = 39.6 km/h = 55 units per second; chosen at 5
										// units per metre; the speed does not follow the scale above:
										// it has its own keys, Shift + and Shift -)
#define	ROBOT_MAX_SLOTS			3		// weapon slots of a robot (tag_weapon1 .. tag_weapon3)

typedef enum {
	WCLASS_LIGHT,
	WCLASS_MEDIUM,
	WCLASS_HEAVY,
	WCLASS_COUNT
} weaponClass_t;

typedef enum {
	WFIRE_BULLET,			// hitscan, tracer
	WFIRE_SHELL,			// projectile with an explosion
	WFIRE_PLASMA,			// projectile, plasma ball
	WFIRE_RAIL,				// hitscan through the line of sight, beam
	WFIRE_SALVO				// 01.12.2026: a salvo of unguided rockets (SALVO_ROCKETS, damage per salvo)
} weaponFire_t;

typedef enum {
	RWEAPON_OSA,			// light: machine gun
	RWEAPON_SHMEL,			// light: rocket pod
	RWEAPON_TOPOR,			// medium: autocannon
	RWEAPON_ISKRA,			// medium: plasma gun
	RWEAPON_TARAN,			// heavy: cannon
	RWEAPON_KOPYO,			// heavy: railgun
	RWEAPON_COUNT
} robotWeapon_t;

typedef enum {
	ROBOT_K7,
	ROBOT_STRIZH,
	ROBOT_MOLOT,
	ROBOT_MECH,			// WALKER 28.11.2026: blockout of a new robot (make_mech_test.py), for trying it
	ROBOT_COUNT
} robotType_t;

#define	ROBOT_STOCK_COUNT		ROBOT_MECH		// robots the bots get: not the blockout

typedef struct {
	const char	*id;			// in accounts and in the userinfo
	const char	*title;
	const char	*description;
	const char	*model;			// player model folder
	int			structure;		// level 1
	int			armor;			// level 1, taken off every hit on the structure (real units)
	int			shield;			// level 1, absorbs damage first, recovers
	int			speed;			// level 1, km/h
	int			price;			// currency
	int			numSlots;
	int			slotClass[ROBOT_MAX_SLOTS];		// weaponClass_t
	int			defaultWeapon[ROBOT_MAX_SLOTS];	// a new robot comes with these
	float		slotOffset[ROBOT_MAX_SLOTS][3];	// mount (tag_weaponN) from the eye: forward, left, up
	int			ability;		// WALKER 02.12.2026: robotAbility_t of the space key (ABILITY_NONE: none)
} robotInfo_t;

typedef struct {
	const char	*id;			// in accounts and in the userinfo
	const char	*title;
	const char	*description;
	int			weaponClass;	// weaponClass_t
	int			fire;			// weaponFire_t
	int			damage;			// level 1, per hit (a shell: at the point of impact)
	int			interval;		// level 1, msec between shots
	int			range;			// metres (x ROBOT_UNITS_PER_METRE in the world), the same on every level
	int			splashRadius;	// shells, units (it goes with the size of the robots, not the range)
	int			projectileSpeed;// shells, metres per second (x ROBOT_UNITS_PER_METRE in the world)
	int			spread;			// bullets, Quake spread (the machine gun has 200)
	int			price;			// currency
	int			length;			// from the mount to the muzzle (tag_flash of the model), units
	int			clip;			// shots in a magazine (30.11.2026)
	int			reload;			// msec to fill an empty magazine (a part: its share)
} robotWeaponInfo_t;

// WALKER (30.11.2026): magazines. The state of each slot lives in the player state
// (server: G_RobotFire; cgame replays it from the snapshot for the own shots and the HUD):
// ammo[] of the unused Quake weapons, sent to the client
#define	SLOT_AMMO( slot )		( 3 + ( slot ) )	// shots left in the magazine
#define	SLOT_RELOAD( slot )		( 6 + ( slot ) )	// > 0 msec of reloading left; <= 0 minus msec without firing
#define	SLOT_TIME( slot )		( 9 + ( slot ) )	// msec to the next shot
#define	WEAPON_IDLE_RELOAD		1000				// msec without firing: a part magazine starts reloading

// WALKER (02.12.2026): the ability of the robot on the space key (the jump key): each robot
// has its own (robotInfo_t ability) - STRIZH the dash, others later (a jump and so on).
// A press spends a charge and the ability works for its duration; a spent charge comes back
// after reload msec, one after another (with all spent: one use per reload). The state in
// ammo[] beside the magazines (pmove: predicted, sent): bg_pmove.c PM_Ability
typedef enum {
	ABILITY_NONE,
	ABILITY_DASH,			// the speed x speedScale (STRIZH: flame from the nozzles)
	ABILITY_COUNT
} robotAbility_t;

typedef struct {
	const char	*id;
	const char	*title;			// the HUD
	int			charges;
	int			duration;		// msec of one use
	int			reload;			// msec to bring back one charge
	float		speedScale;		// ABILITY_DASH
} abilityInfo_t;

extern abilityInfo_t	bg_abilities[ABILITY_COUNT];

#define	ABILITY_AMMO_CHARGES	12		// charges left
#define	ABILITY_AMMO_TIME		13		// > 0 msec of the ability working left
#define	ABILITY_AMMO_RELOAD		14		// > 0 msec to the next charge back
#define	ABILITY_AMMO_TYPE		15		// robotAbility_t of the robot (G_RobotSpawn)
int		BG_WeaponFireStep( int *ammo, int *reload, int *time, int weapon, int msec, qboolean attacking, int *offsets, int maxOffsets );
int		BG_WeaponReloadLength( int weapon, int ammo );	// msec to fill the magazine from ammo
float	BG_WeaponFireShare( int weapon );				// share of the time a weapon fires, firing without a stop

// changeable by the balance cvars (see below), the stock values stay in bg_robots.c
extern robotInfo_t			bg_robots[ROBOT_COUNT];
extern robotWeaponInfo_t	bg_robotWeapons[RWEAPON_COUNT];
extern const char				*bg_weaponClassNames[WCLASS_COUNT];

int		BG_RobotByName( const char *id );		// -1: unknown
int		BG_RobotByModel( const char *model );	// player model "strizh/red" -> ROBOT_STRIZH, K7 for unknown
int		BG_WeaponByName( const char *id );		// -1: unknown
int		BG_RobotStructure( int type, int level );
int		BG_RobotArmor( int type, int level );		// taken off every hit on the structure
int		BG_ArmorHit( int damage, int armor );		// what passes, at least 1 / ARMOR_MIN_PASS of the hit
int		BG_RobotShield( int type, int level );
int		BG_RobotSpeed( int type, int level );		// km/h
int		BG_WeaponDamage( int weapon, int level );
int		BG_WeaponInterval( int weapon, int level );
qboolean BG_WeaponFits( int robot, int slot, int weapon );
int		BG_RobotUpgradeCost( int level );				// development points from level to level + 1
int		BG_WeaponUpgradeCost( int weapon, int level );
int		BG_UpgradeTime( int level );					// seconds from level to level + 1
int		BG_SpeedUpCost( int secondsLeft );				// currency to finish an upgrade at once
int		BG_PlayerLevelXP( int level );					// experience from level to level + 1

// WALKER: balance for tests. Cvar "bal_<id>" of a robot or a weapon holds its parameters in
// table units, separated by spaces, in the order of the enums; empty or missing values are
// the stock ones. Game, cgame and ui read them (CVAR_SYSTEMINFO from the server); the ui
// balance menu (ui_balance.c) writes them.
#define ARMOR_MIN_PASS		5		// the armor stops at most 4/5 of a hit
#define BALANCE_VERSION		"v3"	// first word of a balance cvar; older ones are dropped

typedef enum {
	RPARAM_STRUCTURE,
	RPARAM_ARMOR,
	RPARAM_SHIELD,
	RPARAM_SPEED,
	RPARAM_PRICE,
	RPARAM_COUNT
} robotParam_t;

typedef enum {
	WPARAM_DAMAGE,
	WPARAM_INTERVAL,
	WPARAM_RANGE,
	WPARAM_SPLASH,
	WPARAM_PROJECTILE_SPEED,
	WPARAM_SPREAD,
	WPARAM_PRICE,
	WPARAM_CLIP,			// 30.11.2026, at the end: older balance strings keep their values
	WPARAM_RELOAD,
	WPARAM_COUNT
} weaponParam_t;

typedef struct {
	const char	*name;
	int			minimum;
	int			maximum;
} balanceParam_t;

extern const balanceParam_t	bg_robotParams[RPARAM_COUNT];
extern const balanceParam_t	bg_weaponParams[WPARAM_COUNT];

int		BG_RobotParam( int robot, int param, qboolean stock );
int		BG_WeaponParam( int weapon, int param, qboolean stock );
qboolean BG_WeaponHasParam( int weapon, int param );		// splash only for shells, spread for bullets...
void	BG_SetRobotParam( int robot, int param, int value );	// clamped
void	BG_SetWeaponParam( int weapon, int param, int value );
const char *BG_BalanceCvarName( qboolean weapon, int index );
void	BG_BalanceString( qboolean weapon, int index, char *buffer, int size );	// "" when all stock
void	BG_BalanceRegister( int flags );		// once at the module start
qboolean BG_BalanceUpdate( void );			// every frame: takes changed cvars, qtrue when any

// WALKER: a robot a player brings into the battle: the userinfo walker_robots
// "k7.3:osa.2:osa.1,molot.1:taran.1" (type.level and weapon.level of every slot, "-" for an
// empty slot), read the same way by the game (g_robots.c) and the ui (ui_robotchoice.c)
typedef struct {
	int			type;			// robotWeapon_t, -1 empty slot
	int			level;
} battleWeapon_t;

typedef struct {
	int			type;			// robotType_t
	int			level;
	battleWeapon_t weapons[ROBOT_MAX_SLOTS];	// by slot
	int			paint;			// 01.12.2026: bg_robotPaints, "k7.3/desert:..." (0 - the base paint)
	int			color;			// with ROBOT_PAINT_COLOR: 0xRRGGBB, "k7.3/ff8020:..."
} battleRobot_t;

// WALKER (01.12.2026): paints of a robot the pilot chooses in the hangar - the skins
// models/players/<model>/<part>_<paint>.skin; a robot has those of them that exist
// 01.12.2026: "color" - the paint in any colour the pilot picks (the atlas with grey paint,
// the renderer tints it by the entity's shaderRGBA, bake_walker.py); red and blue removed
#define ROBOT_PAINTS		4
#define ROBOT_PAINT_COLOR	1

// WALKER 04.12.2026: the hangars of a battle (g_hangarMode): own - every player brings his own
// (the online battles), the others are the equal hangars of a local game chosen by the host
#define HANGAR_OWN			0
#define HANGAR_OPEN			1		// any robots and weapons, all of the level g_hangarLevel
#define HANGAR_HOST_SET		2		// all fly the host's squad g_hangarSet
#define HANGAR_OPEN_MAX		3		// any robots and weapons, all of the highest level
extern const char	*bg_robotPaints[ROBOT_PAINTS];			// skin names
extern const char	*bg_robotPaintTitles[ROBOT_PAINTS];		// for the hangar
int		BG_RobotPaintByName( const char *name );			// 0 for an unknown one
int		BG_RobotDefaultColor( int type );					// 0xRRGGBB, the first colour offered
int		BG_ParseColor( const char *text );					// "ff8020" -> 0xff8020, -1 if not six hex digits
void	BG_ColorString( int color, char *text );			// 0xff8020 -> "ff8020" (7 chars; no %x in the QVM printf)
void	BG_RobotParsePaint( const char *token, int type, int *paint, int *color );	// name or colour

int		BG_RobotParseList( const char *list, battleRobot_t *robots, int maxRobots );	// count

// WALKER (29.11.2026): the choice of the robot before every drop, as in War Robots
// (g_robots.c, ui_robotchoice.c): playerState stats[STAT_ROBOT_CHOICE]
#define	ROBOT_CHOICE_LOST_MASK		0x001f	// robots of the hangar destroyed (beacon capture)
#define	ROBOT_CHOICE_INDEX_SHIFT	5		// 3 bits: the robot of the next (or this) drop
#define	ROBOT_CHOICE_INDEX_MASK		7
#define	ROBOT_CHOICE_WAITING		0x0100	// the player waits for the drop, not in the world
#define	ROBOT_CHOICE_OPEN			0x0200	// the choice is possible now (dead or waiting)
#define	ROBOT_CHOICE_SECONDS_SHIFT	10		// 5 bits: seconds until the drop without a choice
#define	ROBOT_CHOICE_SECONDS_MASK	31
#define	ROBOT_CHOICE_SWITCH			0x8000	// 02.12.2026: the change of the robot in the battle (key R,
											// "robotswitch"): the cards are open while the robot is alive
#define	ROBOT_CHOICE_START_TIME		15000	// msec to choose at the start of a battle
#define	ROBOT_CHOICE_WAIT_TIME		10000	// msec to choose after the respawn delay of a loss

#endif
