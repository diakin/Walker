/*
===========================================================================
WALKER: robots in the battle.

A player brings the robots of his account (userinfo walker_robots,
"k7.3:osa.2:osa.1,molot.1:taran.1": type.level and weapon.level of every slot,
"-" for an empty slot, ui_account.c), a bot gets g_botRobots random robots of
g_botLevel with random weapons that fit their slots; the bots of the team
against the human players are one level higher. Each new life takes the next
robot.

The characteristics come from bg_robots.c: the structure is the health (kept in
tenths, ROBOT_HEALTH_SCALE), the armor takes a fixed amount off every hit on
the structure (at most 4/5 of it, BG_ArmorHit), so small bullets do little to a
heavy robot and big shells pass almost whole, the shield takes the damage first and recovers after SHIELD_DELAY
without hits, the speed sets ps.speed (km/h * g_speed / 38). All weapons of the robot fire
while the attack button is held, each at its own rate (G_RobotFire, the shot
itself in g_weapon.c); pmove does not fire (STAT_FIRE_INTERVAL -1). The weapons
of the current robot go to the clients in the player configstring ("w").

At the end of a battle every human player gets his reward: development points,
currency and experience for the damage, destroyed robots, captured beacons and
the victory (server command "reward", cgame hands it to the ui).

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "g_local.h"

#define SHIELD_DELAY		4000	// msec without hits before the shield recovers
#define SHIELD_RECOVERY		12		// percent of the full shield per second

/*
=================
G_RobotParse

robots of a player from his userinfo (BG_RobotParseList)
=================
*/
/*
=================
G_HangarLevel

WALKER 04.12.2026: the level of everything in the equal hangars of a local game
(g_hangarMode 1 and 2 - the level the host chose, 3 - the highest); 0 - the levels
as they come
=================
*/
static int G_HangarLevel( void ) {
	if ( g_hangarMode.integer == HANGAR_OPEN || g_hangarMode.integer == HANGAR_HOST_SET ) {
		return (int)Com_Clamp( 1, ROBOT_LEVELS, g_hangarLevel.integer );
	}
	if ( g_hangarMode.integer == HANGAR_OPEN_MAX ) {
		return ROBOT_LEVELS;
	}
	return 0;
}

/*
=================
G_RobotEqualize

WALKER 04.12.2026: the hangars of a local game are equal for all (g_hangarMode,
chosen by the host in the menu of the server): in the open modes every player
brings the robots and weapons he wants, all of the same level; with the host's
squad all fly the same robots. The server does not take the levels from the
client then.
=================
*/
static void G_RobotEqualize( battleRobot_t *robots, int count ) {
	int		index, slot, hangarLevel = G_HangarLevel();

	if ( !hangarLevel ) {
		return;
	}
	for ( index = 0; index < count; index++ ) {
		battleRobot_t	*robot = &robots[index];

		robot->level = hangarLevel;
		for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
			robot->weapons[slot].level = hangarLevel < WEAPON_LEVELS ? hangarLevel : WEAPON_LEVELS;
		}
	}
}

void G_RobotParse( gclient_t *client, const char *list ) {
	// WALKER 04.12.2026: the host's squad for everybody (the client's own list is not used)
	if ( g_hangarMode.integer == HANGAR_HOST_SET && g_hangarSet.string[0] ) {
		list = g_hangarSet.string;
	}
	client->pers.numRobots = BG_RobotParseList( list, client->pers.robots, ROBOT_HANGAR_SIZE );
	G_RobotEqualize( client->pers.robots, client->pers.numRobots );
	if ( client->pers.robotIndex >= client->pers.numRobots ) {
		client->pers.robotIndex = 0;
	}
}

/*
=================
G_RobotSendList

WALKER 04.12.2026: the robots as the server took them go back to the player
("robots <list>", cgame -> cvar walker_battleRobots), so the cards of the robot
choice (ui_robotchoice.c) show the squad of the equal hangars and not the
player's own hangar. Own hangars (g_hangarMode 0) - an empty list: the player's own.
=================
*/
void G_RobotSendList( gentity_t *ent ) {
	gclient_t	*client = ent->client;
	char		list[MAX_STRING_CHARS];
	int			index, slot;

	if ( !client || ( ent->r.svFlags & SVF_BOT ) ) {
		return;
	}
	list[0] = 0;
	if ( g_hangarMode.integer != HANGAR_OWN ) {
		for ( index = 0; index < client->pers.numRobots; index++ ) {
			battleRobot_t	*robot = &client->pers.robots[index];

			Q_strcat( list, sizeof( list ), va( "%s%s.%i", list[0] ? "," : "", bg_robots[robot->type].id, robot->level ) );
			if ( robot->paint == ROBOT_PAINT_COLOR ) {
				char	color[8];

				BG_ColorString( robot->color, color );
				Q_strcat( list, sizeof( list ), va( "/%s", color ) );
			} else if ( robot->paint > 0 && robot->paint < ROBOT_PAINTS ) {
				Q_strcat( list, sizeof( list ), va( "/%s", bg_robotPaints[robot->paint] ) );
			}
			for ( slot = 0; slot < bg_robots[robot->type].numSlots; slot++ ) {
				if ( robot->weapons[slot].type >= 0 ) {
					Q_strcat( list, sizeof( list ), va( ":%s.%i", bg_robotWeapons[robot->weapons[slot].type].id,
						robot->weapons[slot].level ) );
				} else {
					Q_strcat( list, sizeof( list ), ":-" );
				}
			}
		}
	}
	trap_SendServerCommand( ent - g_entities, va( "robots \"%s\"", list ) );
}


/*
=================
G_RobotRandomWeapon

a weapon of the given class
=================
*/
static int G_RobotRandomWeapon( int weaponClass ) {
	int		choices[RWEAPON_COUNT];
	int		count = 0, index;

	for ( index = 0; index < RWEAPON_COUNT; index++ ) {
		if ( bg_robotWeapons[index].weaponClass == weaponClass ) {
			choices[count++] = index;
		}
	}
	return count ? choices[rand() % count] : -1;
}


/*
=================
G_RobotGiveBot

random robots for a bot, about as strong as the human players
=================
*/
static void G_RobotGiveBot( gentity_t *ent ) {
	gclient_t	*client = ent->client;
	int			index, slot, robotLevel, count, humanTeam = TEAM_FREE;

	for ( index = 0; index < level.maxclients; index++ ) {
		gclient_t	*other = &level.clients[index];
		if ( other->pers.connected == CON_CONNECTED && !( g_entities[index].r.svFlags & SVF_BOT )
			&& ( other->sess.sessionTeam == TEAM_RED || other->sess.sessionTeam == TEAM_BLUE ) ) {
			humanTeam = other->sess.sessionTeam;
			break;
		}
	}
	// WALKER 04.12.2026: the bots fly the host's squad too
	if ( g_hangarMode.integer == HANGAR_HOST_SET && g_hangarSet.string[0] ) {
		client->pers.numRobots = BG_RobotParseList( g_hangarSet.string, client->pers.robots, ROBOT_HANGAR_SIZE );
		if ( client->pers.numRobots > 0 ) {
			G_RobotEqualize( client->pers.robots, client->pers.numRobots );
			return;
		}
	}
	robotLevel = g_botLevel.integer;
	if ( humanTeam != TEAM_FREE && client->sess.sessionTeam != humanTeam ) {
		robotLevel++;		// the enemies are a little stronger
	}
	if ( G_HangarLevel() ) {
		robotLevel = G_HangarLevel();	// WALKER 04.12.2026: equal hangars - the same level as the players
	}
	if ( robotLevel < 1 ) {
		robotLevel = 1;
	} else if ( robotLevel > ROBOT_LEVELS ) {
		robotLevel = ROBOT_LEVELS;
	}
	count = g_botRobots.integer;
	if ( count < 1 ) {
		count = 1;
	} else if ( count > ROBOT_HANGAR_SIZE ) {
		count = ROBOT_HANGAR_SIZE;
	}
	for ( index = 0; index < count; index++ ) {
		battleRobot_t		*robot = &client->pers.robots[index];
		const robotInfo_t	*info;

		robot->type = rand() % ROBOT_STOCK_COUNT;	// WALKER: not the blockout robot
		robot->level = robotLevel;
		info = &bg_robots[robot->type];
		for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
			robot->weapons[slot].type = slot < info->numSlots ? G_RobotRandomWeapon( info->slotClass[slot] ) : -1;
			robot->weapons[slot].level = robotLevel;
		}
	}
	client->pers.numRobots = count;
}


/*
=================
G_RobotCurrent

the robot this player flies now (chosen before the drop, G_RobotDrop)
=================
*/
battleRobot_t *G_RobotCurrent( gclient_t *client ) {
	static battleRobot_t	standard = { ROBOT_K7, 1, { { RWEAPON_OSA, 1 }, { RWEAPON_OSA, 1 }, { -1, 1 } } };
	int						index;

	if ( client->pers.numRobots <= 0 ) {
		return &standard;
	}
	index = client->pers.robotIndex;		// chosen before the drop (G_RobotDrop, Cmd_Robot_f)
	if ( index < 0 || index >= client->pers.numRobots ) {
		index = 0;
	}
	return &client->pers.robots[index];
}


/*
=================
G_RobotModel

player model of the current robot with the paint chosen for it in the hangar
(01.12.2026, walker_robots "k7.3/desert:..."): "walker/desert". Before: the paint of the
userinfo model was kept for every robot ("walker/red" -> "strizh/red")
=================
*/
void G_RobotModel( gclient_t *client, char *model, int size ) {
	const battleRobot_t	*robot = G_RobotCurrent( client );
	int					paint = robot->paint >= 0 && robot->paint < ROBOT_PAINTS ? robot->paint : 0;

	Com_sprintf( model, size, "%s/%s", bg_robots[robot->type].model, bg_robotPaints[paint] );
}


/*
=================
G_TestModel

g_testModel mech, or the map's "testmodel" (g_mapModel): every robot and player with that
model, keeping the paint (28.11.2026, the blockout of a new robot on the test map
wk_mechtest); the characteristics stay those of the robot
=================
*/
void G_TestModel( char *model, int size ) {
	const char	*skin = strchr( model, '/' );
	char		paint[MAX_QPATH];
	const char	*testModel = g_testModel.string[0] ? g_testModel.string : g_mapModel.string;

	if ( !testModel[0] ) {
		return;
	}
	paint[0] = 0;
	if ( skin ) {
		Q_strncpyz( paint, skin, sizeof( paint ) );
	}
	Com_sprintf( model, size, "%s%s", testModel, paint );
}


/*
=================
G_RobotSpawn

characteristics of the current robot on a new life
=================
*/
void G_RobotSpawn( gentity_t *ent ) {
	gclient_t		*client = ent->client;
	battleRobot_t	*robot;
	const robotInfo_t *info;

	if ( ( ent->r.svFlags & SVF_BOT ) && client->pers.numRobots <= 0 ) {
		G_RobotGiveBot( ent );
		ClientUserinfoChanged( ent - g_entities );
	}
	robot = G_RobotCurrent( client );
	info = &bg_robots[robot->type];

	client->pers.maxHealth = BG_RobotStructure( robot->type, robot->level ) / ROBOT_HEALTH_SCALE;
	client->ps.stats[STAT_MAX_HEALTH] = client->pers.maxHealth;
	ent->health = client->ps.stats[STAT_HEALTH] = client->pers.maxHealth;
	client->ps.stats[STAT_MAX_SHIELD] = BG_RobotShield( robot->type, robot->level ) / ROBOT_HEALTH_SCALE;
	client->ps.stats[STAT_SHIELD] = client->ps.stats[STAT_MAX_SHIELD];
	client->ps.stats[STAT_FIRE_INTERVAL] = -1;		// pmove does not fire: G_RobotFire

	// a new robot: the damage the others did to the previous one is forgotten
	{
		int		other;

		for ( other = 0; other < level.maxclients; other++ ) {
			gclient_t	*attacker = &level.clients[other];
			if ( attacker->pers.connected == CON_CONNECTED && attacker->damageTo[ent->s.number] ) {
				attacker->damageTo[ent->s.number] = 0;
				if ( !( g_entities[other].r.svFlags & SVF_BOT ) ) {
					trap_SendServerCommand( other, va( "dmg %i 0", ent->s.number ) );
				}
			}
		}
	}
	client->shieldHitTime = 0;
	client->shieldResidual = 0;
	memset( client->slotTime, 0, sizeof( client->slotTime ) );
	// full magazines (30.11.2026)
	{
		int		slot;

		for ( slot = 0; slot < ROBOT_MAX_SLOTS; slot++ ) {
			int		type = slot < info->numSlots ? robot->weapons[slot].type : -1;

			client->ps.ammo[SLOT_AMMO( slot )] = type >= 0 ? bg_robotWeapons[type].clip : 0;
			client->ps.ammo[SLOT_RELOAD( slot )] = 0;
			client->ps.ammo[SLOT_TIME( slot )] = 0;
		}
	}
	// the ability of the space key (02.12.2026, bg_pmove.c PM_Ability): all charges
	client->ps.ammo[ABILITY_AMMO_TYPE] = info->ability;
	client->ps.ammo[ABILITY_AMMO_CHARGES] = bg_abilities[info->ability].charges;
	client->ps.ammo[ABILITY_AMMO_TIME] = 0;
	client->ps.ammo[ABILITY_AMMO_RELOAD] = 0;
	client->ps.eFlags &= ~EF_ABILITY;
	ent->flags |= FL_NO_KNOCKBACK;		// bullets do not push a walking robot

	// the HUD and the bots see one Quake weapon; the real ones are in the slots
	client->ps.stats[STAT_WEAPONS] = ( 1 << WP_MACHINEGUN );
	client->ps.ammo[WP_MACHINEGUN] = -1;
	client->ps.weapon = WP_MACHINEGUN;
}


/*
=================
G_RobotSpeed

ps.speed of the current robot
=================
*/
/*
=================
G_RobotReach

units: the longest range of the weapons of the current robot (bots keep a distance by it)
=================
*/
float G_RobotReach( gclient_t *client ) {
	battleRobot_t	*robot = G_RobotCurrent( client );
	int				slot, reach = 0;

	for ( slot = 0 ; slot < ROBOT_MAX_SLOTS ; slot++ ) {
		int		type = robot->weapons[slot].type;
		if ( type >= 0 && type < RWEAPON_COUNT && bg_robotWeapons[type].range > reach ) {
			reach = bg_robotWeapons[type].range;
		}
	}
	return reach * ROBOT_UNITS_PER_METRE;
}

float G_RobotSpeed( gclient_t *client ) {
	battleRobot_t	*robot = G_RobotCurrent( client );
	return BG_RobotSpeed( robot->type, robot->level ) * g_speed.value / ROBOT_SPEED_UNITS;
}


/*
=================
G_RobotFire

every slot fires at its own rate while the attack button is held
=================
*/
/*
=================
Cmd_Lock_f / G_RobotLockDistance

WALKER 29.11.2026: "lock <client>" from the cgame: the target in its frame (cg_target.c),
-1 none. The distance to it in metres, as the cgame measures it, -1 without a valid
target (it fired at nothing in particular: every weapon fires)
=================
*/
void Cmd_Lock_f( gentity_t *ent ) {
	char	arg[MAX_TOKEN_CHARS];
	int		target;

	if ( trap_Argc() < 2 ) {
		return;
	}
	trap_Argv( 1, arg, sizeof( arg ) );
	target = atoi( arg );
	ent->client->pers.lockTarget = ( target >= 0 && target < level.maxclients ) ? target + 1 : 0;
}

static float G_RobotLockDistance( gentity_t *ent ) {
	gentity_t	*target;

	if ( ent->client->pers.lockTarget <= 0 ) {
		return -1;
	}
	target = &g_entities[ent->client->pers.lockTarget - 1];
	if ( target == ent || !target->inuse || !target->client || target->health <= 0
		|| target->client->sess.sessionTeam == TEAM_SPECTATOR
		|| ( g_gametype.integer >= GT_TEAM && target->client->sess.sessionTeam == ent->client->sess.sessionTeam ) ) {
		return -1;
	}
	return Distance( target->client->ps.origin, ent->client->ps.origin ) / ROBOT_UNITS_PER_METRE;
}

void G_RobotFire( gentity_t *ent, int msec ) {
	gclient_t		*client = ent->client;
	battleRobot_t	*robot;
	qboolean		attacking;
	float			lockDistance;
	int				slot;

	if ( ent->health <= 0 || client->sess.sessionTeam == TEAM_SPECTATOR || level.intermissiontime ) {
		return;
	}
	robot = G_RobotCurrent( client );
	attacking = ( client->buttons & BUTTON_ATTACK ) != 0;
	lockDistance = attacking ? G_RobotLockDistance( ent ) : -1;
	for ( slot = 0; slot < bg_robots[robot->type].numSlots; slot++ ) {
		battleWeapon_t	*weapon = &robot->weapons[slot];

		int				offsets[16], shots, shot;
		qboolean		firing;

		if ( weapon->type < 0 ) {
			continue;
		}
		// the target in the frame is beyond this weapon (its label is grey): it holds fire
		firing = attacking && !( lockDistance >= 0 && lockDistance > bg_robotWeapons[weapon->type].range );
		// magazine, reload and the next shot (30.11.2026): the same steps run the cgame
		// for the own shots (BG_WeaponFireStep)
		shots = BG_WeaponFireStep( &client->ps.ammo[SLOT_AMMO( slot )], &client->ps.ammo[SLOT_RELOAD( slot )],
			&client->ps.ammo[SLOT_TIME( slot )], weapon->type, msec, firing, offsets, 16 );
		for ( shot = 0; shot < shots && shot < 16; shot++ ) {
			// the shot was due offset msec before the end of this command: the server runs
			// the bots once a frame (50 msec), so several shots may come at once
			G_RobotFireWeapon( ent, slot, weapon->type, weapon->level, client->ps.commandTime + offsets[shot] );
		}
	}
	if ( attacking ) {
		client->ps.eFlags |= EF_FIRING;
	}
}


/*
=================
G_RobotBalanceChanged

the test balance changed (bg_robots.c): the robots in the battle take the new
structure and shield at once, keeping the share they have left
=================
*/
void G_RobotBalanceChanged( void ) {
	int		index;

	for ( index = 0; index < level.maxclients; index++ ) {
		gentity_t		*ent = &g_entities[index];
		gclient_t		*client = ent->client;
		battleRobot_t	*robot;
		int				structure, shield;

		if ( !ent->inuse || client->pers.connected != CON_CONNECTED || client->sess.sessionTeam == TEAM_SPECTATOR ) {
			continue;
		}
		robot = G_RobotCurrent( client );
		structure = BG_RobotStructure( robot->type, robot->level ) / ROBOT_HEALTH_SCALE;
		shield = BG_RobotShield( robot->type, robot->level ) / ROBOT_HEALTH_SCALE;
		if ( structure < 1 ) {
			structure = 1;
		}
		if ( ent->health > 0 && client->ps.stats[STAT_MAX_HEALTH] > 0 && structure != client->ps.stats[STAT_MAX_HEALTH] ) {
			ent->health = (int)( (float)ent->health * structure / client->ps.stats[STAT_MAX_HEALTH] + 0.5f );
			if ( ent->health < 1 ) {
				ent->health = 1;
			}
			client->ps.stats[STAT_HEALTH] = ent->health;
		}
		if ( client->ps.stats[STAT_MAX_SHIELD] > 0 ) {
			client->ps.stats[STAT_SHIELD] = (int)( (float)client->ps.stats[STAT_SHIELD] * shield / client->ps.stats[STAT_MAX_SHIELD] + 0.5f );
		} else if ( ent->health > 0 ) {
			client->ps.stats[STAT_SHIELD] = shield;		// had none: full
		}
		client->pers.maxHealth = structure;
		client->ps.stats[STAT_MAX_HEALTH] = structure;
		client->ps.stats[STAT_MAX_SHIELD] = shield;
	}
}


/*
=================
G_RobotWeaponList

"osa.2,osa.1" - the weapons of the current robot by slot with their levels, for the
player configstring
=================
*/
const char *G_RobotWeaponList( gclient_t *client ) {
	static char		list[64];
	battleRobot_t	*robot = G_RobotCurrent( client );
	int				slot;

	list[0] = 0;
	for ( slot = 0; slot < bg_robots[robot->type].numSlots; slot++ ) {
		int		type = robot->weapons[slot].type;
		if ( type >= 0 ) {
			Q_strcat( list, sizeof( list ), va( "%s%s.%i", slot ? "," : "", bg_robotWeapons[type].id, robot->weapons[slot].level ) );
		} else {
			Q_strcat( list, sizeof( list ), slot ? ",-" : "-" );
		}
	}
	return list;
}


/*
=================
G_RobotAbsorb

the shield takes the damage first, the armor takes its percent off the rest;
returns what reaches the structure. 03.12.2026: the shield covers only the front half
(the cabin side): shieldCovers qfalse - a hit from behind goes past it (G_Damage)
=================
*/
int G_RobotAbsorb( gentity_t *targ, int damage, qboolean shieldCovers ) {
	gclient_t		*client = targ->client;
	battleRobot_t	*robot;
	int				absorbed, armor;

	if ( !client || damage <= 0 ) {
		return damage;
	}
	client->shieldHitTime = level.time;		// any hit holds the recovery of the shield
	absorbed = !shieldCovers ? 0 : ( client->ps.stats[STAT_SHIELD] < damage ? client->ps.stats[STAT_SHIELD] : damage );
	client->ps.stats[STAT_SHIELD] -= absorbed;
	damage -= absorbed;
	if ( damage <= 0 ) {
		return 0;
	}
	robot = G_RobotCurrent( client );
	armor = BG_RobotArmor( robot->type, robot->level );
	// in real units (the armor is not scaled), back to tenths rounded
	damage = ( BG_ArmorHit( damage * ROBOT_HEALTH_SCALE, armor ) + ROBOT_HEALTH_SCALE / 2 ) / ROBOT_HEALTH_SCALE;
	return damage > 0 ? damage : 1;
}


/*
=================
G_RobotThink

the shield recovers after SHIELD_DELAY without hits
=================
*/
void G_RobotThink( gentity_t *ent, int msec ) {
	gclient_t	*client = ent->client;
	int			maximum = client->ps.stats[STAT_MAX_SHIELD];

	if ( maximum <= 0 || ent->health <= 0 || client->ps.stats[STAT_SHIELD] >= maximum
		|| level.time - client->shieldHitTime < SHIELD_DELAY ) {
		return;
	}
	client->shieldResidual += maximum * SHIELD_RECOVERY * msec;
	client->ps.stats[STAT_SHIELD] += client->shieldResidual / 100000;
	client->shieldResidual %= 100000;
	if ( client->ps.stats[STAT_SHIELD] > maximum ) {
		client->ps.stats[STAT_SHIELD] = maximum;
	}
}


/*
=================
G_FogThink

WALKER 05.12.2026: the purple fog at the edge of the map (wk_spires, worldspawn "fogzone"
"<inner> <outer>": half sizes of squares around the centre). A robot in the fog loses its
structure, faster the deeper it goes: 5 % of the maximum a second at the edge of the fog,
50 % at the wall in its depth (a robot walking straight in dies about at the wall). The
shield and the armour do not help. The hits come every FOG_TICK, not every frame.
=================
*/
#define FOG_TICK	250

void G_FogThink( gentity_t *ent, int msec ) {
	gclient_t	*client = ent->client;
	float		depth, share, rate;
	int			damage;

	if ( level.fogOuter <= level.fogInner || ent->health <= 0 || client->ps.pm_type != PM_NORMAL ) {
		client->fogResidual = 0;
		return;
	}
	depth = fabs( ent->r.currentOrigin[0] ) > fabs( ent->r.currentOrigin[1] ) ? fabs( ent->r.currentOrigin[0] ) : fabs( ent->r.currentOrigin[1] );
	depth -= level.fogInner;
	if ( depth <= 0 ) {
		client->fogResidual = 0;
		return;
	}
	share = depth / ( level.fogOuter - level.fogInner );
	if ( share > 1 ) {
		share = 1;
	}
	rate = 0.05f + 0.45f * share * share;		// share of the maximum structure a second
	client->fogResidual += (int)( rate * client->ps.stats[STAT_MAX_HEALTH] * msec );
	if ( level.time - client->fogTime < FOG_TICK ) {
		return;
	}
	client->fogTime = level.time;
	damage = client->fogResidual / 1000;
	if ( damage <= 0 ) {
		return;
	}
	client->fogResidual -= damage * 1000;
	G_Damage( ent, NULL, NULL, NULL, NULL, damage, DAMAGE_NO_PROTECTION | DAMAGE_NO_KNOCKBACK, MOD_FOG );
}


/*
=================
G_BattleScore

WALKER 04.12.2026: the score of a battle for the results (the place in the team), as the
honour points of War Robots: the damage first, then the kills, beacons and assists
=================
*/
int G_BattleScore( gclient_t *client ) {
	return client->pers.damageDealt / 1000 + client->pers.kills * 60 + client->pers.captures * 50 + client->pers.assists * 30;
}

/*
=================
G_RobotRewards

at the start of the intermission: the reward of every human player; 04.12.2026: the
results of all the players (bots too) to everybody - "wstats", the screen of the
results after the battle (ui_battleresult.c)
=================
*/
void G_RobotRewards( void ) {
	char	stats[MAX_STRING_CHARS];
	int		index, winner = TEAM_FREE, bestScore = -99999;
	char	battle[32];

	// the QVM printf has no %x: two decimal numbers
	Com_sprintf( battle, sizeof( battle ), "%i_%i", rand() & 0x7fff, ( level.startTime ^ trap_Milliseconds() ) & 0x7fffffff );

	if ( g_gametype.integer >= GT_TEAM ) {
		if ( level.teamScores[TEAM_RED] > level.teamScores[TEAM_BLUE] ) {
			winner = TEAM_RED;
		} else if ( level.teamScores[TEAM_BLUE] > level.teamScores[TEAM_RED] ) {
			winner = TEAM_BLUE;
		}
	} else {
		for ( index = 0; index < level.maxclients; index++ ) {
			if ( level.clients[index].pers.connected == CON_CONNECTED
				&& level.clients[index].ps.persistant[PERS_SCORE] > bestScore ) {
				bestScore = level.clients[index].ps.persistant[PERS_SCORE];
			}
		}
	}

	Com_sprintf( stats, sizeof( stats ), "wstats %i", winner );
	for ( index = 0; index < level.maxclients; index++ ) {
		gclient_t	*client = &level.clients[index];
		int			damage, points, currency, xp, team;
		qboolean	won;

		if ( client->pers.connected != CON_CONNECTED ) {
			continue;
		}
		team = client->sess.sessionTeam;
		if ( team == TEAM_SPECTATOR ) {
			if ( client->pers.robotsLost <= 0 && !client->pers.damageDealt && !client->pers.kills ) {
				continue;		// only watched
			}
			team = client->pers.playedTeam;
		}
		if ( g_gametype.integer >= GT_TEAM ) {
			won = winner != TEAM_FREE && client->sess.sessionTeam == winner;
			if ( client->sess.sessionTeam == TEAM_SPECTATOR && client->pers.robotsLost > 0 ) {
				won = winner != TEAM_FREE && client->pers.playedTeam == winner;	// lost all robots, watched
			}
		} else {
			won = client->ps.persistant[PERS_SCORE] >= bestScore;
		}
		damage = client->pers.damageDealt;
		points = 40 + client->pers.kills * 25 + damage / 2000 + client->pers.captures * 20 + ( won ? 60 : 0 );
		// WALKER 05.12.2026: credits also for the damage and the assists; whoever did nothing
		// (no damage, kills, beacons or assists) gets only the base 100, without the victory
		currency = 100 + client->pers.kills * 15 + client->pers.captures * 10 + damage / 2000 + client->pers.assists * 5;
		if ( won && ( damage > 0 || client->pers.kills || client->pers.captures || client->pers.assists ) ) {
			currency += 150;
		}
		xp = 50 + client->pers.kills * 20 + damage / 1500 + client->pers.captures * 15 + ( won ? 100 : 0 );
		// client team score damage assists kills beacons points credits experience
		Q_strcat( stats, sizeof( stats ), va( " %i %i %i %i %i %i %i %i %i %i", index, team, G_BattleScore( client ), damage,
			client->pers.assists, client->pers.kills, client->pers.captures, points, currency, xp ) );
		if ( g_entities[index].r.svFlags & SVF_BOT ) {
			continue;		// bots get no reward, only the line of the results
		}
		trap_SendServerCommand( index, va( "reward %s %i %i %i %i %i %i %i", battle, points, currency, xp,
			client->pers.kills, damage, client->pers.captures, won ) );
	}
	trap_SendServerCommand( -1, stats );
}


/*
==============================================================================

WALKER (29.11.2026): the choice of the robot before every drop, as in War Robots.

At the start of a battle and after the loss of a robot a human player with more
than one robot to fly chooses the robot of the next drop (ui_robotchoice.c: cards
of the robots of his hangar, a click sends "robot <index>"). While he chooses at
the start he is not in the world (choosingRobot): no collision, no damage, nobody
sees him (SVF_NOCLIENT, bots too), the view from the intermission point. After a
loss he may choose while dead; if the respawn delay ends without a choice, he
waits the same way. Without a choice the drop comes by itself after
ROBOT_CHOICE_START_TIME / ROBOT_CHOICE_WAIT_TIME with the robot marked (the first
one not lost). Beacon capture: a lost robot cannot be chosen again. Bots and
g_robotChoice 0 (tests) - no choice, the robots by turns.

02.12.2026: the change of the robot in the battle. The key R ("robotswitch", bound in
default.cfg and once by the cgame) opens the same cards while the robot is alive
(switchingRobot, ROBOT_CHOICE_SWITCH); a click on another robot takes the robot out of
the battle and the new one enters at once at a spawn point of the team, with full
structure (ClientSpawn). The robot of the battle or R / ESC again - the cards close and
nothing changes. The robot taken out is not lost (beacon capture), it may come back.
Works with g_robotChoice 0 too; bots do not change robots.

==============================================================================
*/

/*
=================
G_RobotChoosable

a robot of the hangar the player may fly now
=================
*/
static qboolean G_RobotChoosable( gclient_t *client, int index ) {
	if ( index < 0 || index >= client->pers.numRobots || client->pers.robots[index].type < 0 ) {
		return qfalse;
	}
	if ( g_gametype.integer == GT_BEACONS && ( client->pers.robotLostMask & ( 1 << index ) ) ) {
		return qfalse;
	}
	return qtrue;
}

/*
=================
G_RobotChoiceNeeded

the player chooses the robot of his next drop
=================
*/
qboolean G_RobotChoiceNeeded( gentity_t *ent ) {
	gclient_t	*client = ent->client;
	int			index, count = 0;

	if ( !client || ( ent->r.svFlags & SVF_BOT ) || !g_robotChoice.integer
		|| client->sess.sessionTeam == TEAM_SPECTATOR || level.intermissiontime ) {
		return qfalse;
	}
	for ( index = 0; index < client->pers.numRobots; index++ ) {
		if ( G_RobotChoosable( client, index ) ) {
			count++;
		}
	}
	return count > 1;
}

/*
=================
G_RobotLost

beacon capture: the current robot is destroyed; the next drop marks the next one
=================
*/
void G_RobotLost( gclient_t *client ) {
	int		step;

	client->pers.robotLostMask |= 1 << client->pers.robotIndex;
	client->pers.robotChosen = qfalse;
	// WALKER 03.12.2026: a bot takes the robot its team needs, if it has one (ai_walker.c)
	if ( g_entities[client - level.clients].r.svFlags & SVF_BOT ) {
		int		pick = G_BotPickRobot( client, client->pers.robotLostMask );

		if ( pick >= 0 && G_RobotChoosable( client, pick ) ) {
			client->pers.robotIndex = pick;
			return;
		}
	}
	for ( step = 1; step <= client->pers.numRobots; step++ ) {
		int		index = ( client->pers.robotIndex + step ) % ( client->pers.numRobots > 0 ? client->pers.numRobots : 1 );
		if ( G_RobotChoosable( client, index ) ) {
			client->pers.robotIndex = index;
			return;
		}
	}
}

/*
=================
G_RobotWaitChoice

the player leaves the world and waits for the drop (a choice or msec)
=================
*/
void G_RobotWaitChoice( gentity_t *ent, int msec ) {
	gclient_t	*client = ent->client;

	client->pers.choosingRobot = qtrue;
	client->pers.robotChosen = qfalse;
	client->pers.choiceDeadline = level.time + msec;
	if ( !G_RobotChoosable( client, client->pers.robotIndex ) ) {
		G_RobotLost( client );		// marks the first robot that can fly (the lost one stays lost)
	}

	FindIntermissionPoint();
	G_SetOrigin( ent, level.intermission_origin );
	VectorCopy( level.intermission_origin, client->ps.origin );
	SetClientViewAngle( ent, level.intermission_angle );
	VectorClear( client->ps.velocity );
	client->ps.pm_type = PM_FREEZE;
	client->ps.eFlags &= ~EF_DEAD;
	client->ps.eFlags ^= EF_TELEPORT_BIT;		// the view does not slide to the new place
	ent->health = client->ps.stats[STAT_HEALTH] = client->ps.stats[STAT_MAX_HEALTH] > 0 ? client->ps.stats[STAT_MAX_HEALTH] : 100;
	ent->takedamage = qfalse;
	ent->r.contents = 0;
	ent->r.svFlags |= SVF_NOCLIENT;
	ent->s.eFlags |= EF_NODRAW;
	trap_LinkEntity( ent );
}

/*
=================
G_RobotDrop

the waiting player comes into the battle on the chosen robot
=================
*/
void G_RobotDrop( gentity_t *ent ) {
	gclient_t	*client = ent->client;
	gentity_t	*tent;

	client->pers.choosingRobot = qfalse;
	ent->r.svFlags &= ~SVF_NOCLIENT;
	ent->s.eFlags &= ~EF_NODRAW;
	ClientUserinfoChanged( ent - g_entities );		// the model of the chosen robot
	ClientSpawn( ent );
	client->pers.robotChosen = qfalse;
	tent = G_TempEntity( client->ps.origin, EV_PLAYER_TELEPORT_IN );
	tent->s.clientNum = ent->s.clientNum;
}

/*
=================
G_RobotChoiceThink

every command frame of a waiting player (instead of the move): the drop
without a choice when the time is up
=================
*/
void G_RobotChoiceThink( gentity_t *ent ) {
	gclient_t	*client = ent->client;

	client->ps.pm_type = PM_FREEZE;
	VectorClear( client->ps.velocity );
	if ( level.time >= client->pers.choiceDeadline || !G_RobotChoiceNeeded( ent ) ) {
		G_RobotDrop( ent );
	}
}

/*
=================
G_RobotChoiceStat

stats[STAT_ROBOT_CHOICE] (bg_robots.h ROBOT_CHOICE_*)
=================
*/
int G_RobotChoiceStat( gclient_t *client ) {
	gentity_t	*ent = g_entities + ( client - level.clients );
	int			value, seconds = 0;
	qboolean	open = qfalse;

	value = ( g_gametype.integer == GT_BEACONS ? client->pers.robotLostMask : 0 ) & ROBOT_CHOICE_LOST_MASK;
	value |= ( client->pers.robotIndex & ROBOT_CHOICE_INDEX_MASK ) << ROBOT_CHOICE_INDEX_SHIFT;
	if ( client->pers.choosingRobot ) {
		value |= ROBOT_CHOICE_WAITING;
		open = qtrue;
		seconds = ( client->pers.choiceDeadline - level.time + 999 ) / 1000;
	} else if ( client->pers.switchingRobot && client->ps.stats[STAT_HEALTH] > 0 ) {
		value |= ROBOT_CHOICE_SWITCH;
		open = qtrue;
	} else if ( client->ps.stats[STAT_HEALTH] <= 0 && client->sess.sessionTeam != TEAM_SPECTATOR
		&& G_RobotChoiceNeeded( ent ) ) {
		open = qtrue;		// dead: choose during the respawn delay
		seconds = ( client->respawnTime - level.time + 999 ) / 1000;
	}
	if ( open ) {
		value |= ROBOT_CHOICE_OPEN;
	}
	seconds = seconds < 0 ? 0 : ( seconds > ROBOT_CHOICE_SECONDS_MASK ? ROBOT_CHOICE_SECONDS_MASK : seconds );
	value |= seconds << ROBOT_CHOICE_SECONDS_SHIFT;
	return value;
}

/*
=================
G_RobotSwitch

02.12.2026: the robot leaves the battle, the chosen one enters at a spawn point of the team
=================
*/
static void G_RobotSwitch( gentity_t *ent, int index ) {
	gclient_t	*client = ent->client;
	gentity_t	*tent;

	tent = G_TempEntity( client->ps.origin, EV_PLAYER_TELEPORT_OUT );
	tent->s.clientNum = ent->s.clientNum;
	client->pers.robotIndex = index;
	client->pers.robotChosen = qtrue;
	G_RobotDrop( ent );
	trap_SendServerCommand( ent - g_entities, va( "cp \"%s\n\"", bg_robots[client->pers.robots[index].type].title ) );
}

/*
=================
Cmd_RobotSwitch_f

"robotswitch" (key R): open or close the cards of the change of the robot in the battle
=================
*/
void Cmd_RobotSwitch_f( gentity_t *ent ) {
	gclient_t	*client = ent->client;
	int			index, count = 0;

	if ( !client || ( ent->r.svFlags & SVF_BOT ) || client->sess.sessionTeam == TEAM_SPECTATOR
		|| level.intermissiontime || client->pers.choosingRobot || client->ps.stats[STAT_HEALTH] <= 0 ) {
		client->pers.switchingRobot = qfalse;
		return;
	}
	if ( client->pers.switchingRobot ) {
		client->pers.switchingRobot = qfalse;
		return;
	}
	for ( index = 0; index < client->pers.numRobots; index++ ) {
		if ( G_RobotChoosable( client, index ) ) {
			count++;
		}
	}
	if ( count < 2 ) {
		trap_SendServerCommand( ent - g_entities, "cp \"No other robot to change to\n\"" );
		return;
	}
	client->pers.switchingRobot = qtrue;
}

/*
=================
Cmd_Robot_f

"robot <index>": the robot of the next drop (a waiting player drops at once)
=================
*/
void Cmd_Robot_f( gentity_t *ent ) {
	gclient_t	*client = ent->client;
	char		argument[16];
	int			index;

	if ( trap_Argc() < 2 || !client ) {
		return;
	}
	trap_Argv( 1, argument, sizeof( argument ) );
	index = atoi( argument );
	if ( !G_RobotChoosable( client, index ) ) {
		return;
	}
	if ( !client->pers.choosingRobot && client->ps.stats[STAT_HEALTH] > 0 ) {
		// 02.12.2026: the change in the battle (key R) - only from the open cards
		if ( !client->pers.switchingRobot ) {
			return;
		}
		client->pers.switchingRobot = qfalse;
		if ( index != client->pers.robotIndex ) {
			G_RobotSwitch( ent, index );
		}
		return;
	}
	client->pers.robotIndex = index;
	client->pers.robotChosen = qtrue;
	if ( client->pers.choosingRobot ) {
		G_RobotDrop( ent );
	}
}
