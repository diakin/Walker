/*
===========================================================================
WALKER: tactics of the bots (03.12.2026, BOTS.md).

The Quake III bot keeps its states (seek, fight, chase, retreat) and its
movement; this file decides what a robot should do in them:

- the role of the robot (STRIZH scout, K7 fighter, MOLOT tank);
- the distance of the fight by the pair "my weapons - his weapons": the range
  of the weapons that pass his armour, the role share of it, kiting when mine
  reach farther;
- the lead of the shells (SHMEL, ISKRA, TARAN): the Quake weapon of a robot is
  the machine gun, so the bot aimed where the target is;
- the choice of the target by a score (time to destroy it, it fires at me, its
  back to me - the shield covers only the front, on a beacon, the team focus,
  fewer bots on it already) with a margin against jumping between targets;
- leaving the fight: the structure below the role threshold, outnumbered, the
  shield down (STRIZH: the shield returns after 4 s without hits); away to the
  team mates or to a point far from the enemy, the torso and the shield still
  to the enemy;
- the dash of STRIZH: to a beacon far away (keeping a charge), out of a fight;
- going round to the back of an enemy who looks away;
- the team coordinator once a second: beacons for the bots of each team (a
  majority of the beacons, defence from the edge of the circle, two or three
  together at the weakest enemy beacon), groups of three with a common target
  in the team game; the robot of the next life by the need of the team;
- short team messages now and then on what really happens ("Holding B",
  "Enemy at beacon C", "Fall back!", "Flanking right!").

The skill of the bot (1..5) turns the parts on one by one: 2 - the lead and
the structure threshold, 3 - the target score, the distance by the weapons,
the retreat goal, outnumbered; 4 - the shield, going round; the coordinator
works on every skill.

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/
#include "g_local.h"
#include "botlib.h"
#include "be_aas.h"
#include "be_ea.h"
#include "be_ai_char.h"
#include "be_ai_chat.h"
#include "be_ai_gen.h"
#include "be_ai_goal.h"
#include "be_ai_move.h"
#include "be_ai_weap.h"
//
#include "ai_main.h"
#include "ai_dmq3.h"
#include "ai_walker.h"
#include "chars.h"
#include "inv.h"

extern bot_state_t	*botstates[MAX_CLIENTS];
extern vmCvar_t		bot_nochat;

#define WROLE_SCOUT			0
#define WROLE_FIGHTER		1
#define WROLE_TANK			2

#define RETREAT_NONE		0
#define RETREAT_STRUCTURE	1
#define RETREAT_OUTNUMBERED	2
#define RETREAT_SHIELD		3

#define TEAM_GROUP_SIZE		3
#define MAX_GROUPS			( MAX_CLIENTS / TEAM_GROUP_SIZE + 1 )

#define CHAT_TEAM_GAP		14.0f	// s between two messages of a team (urgent ones: half)
#define CHAT_BOT_GAP		30.0f	// s between two messages of one bot
#define CHAT_ALL_GAP		25.0f	// "free for all": between two messages of all the bots

typedef struct {
	int		spawnCount;		// PERS_SPAWN_COUNT of the life the state is for
	int		retreatReason;
	int		retreatSaid;	// the reason told to the team already
	float	abilityTime;	// the last use of the ability
	int		flankSide;		// the side going round now (0 none) - for the message
	float	chatTime;		// the last message
	int		kills;			// pers.kills seen
	int		beacon;			// the coordinator: the beacon (-1 none)
	qboolean defend;		// keep it (stand at the edge), not take it
	float	assignTime;
	int		group;			// the team game: the group (-1 none)
	vec3_t	retreatPoint;
	int		retreatArea;
	float	retreatTime;	// the retreat point is good until
} walkerBot_t;

typedef struct {
	int		leader;			// client, -1
	int		focus;			// the common target, -1
	int		members;
	vec3_t	centre;
} walkerGroup_t;

typedef struct {
	float	work;			// units: the range of the weapons that pass the armour of the target
	float	reach;			// units: the longest range
	float	shellSpeed;		// units/s: the main weapon is a shell (0 - instant)
	float	shieldDps;		// damage per second of all the weapons on a shield
	float	armourDps;		// the same on the structure behind the armour
} walkerProfile_t;

static walkerBot_t		walkerBots[MAX_CLIENTS];
static walkerGroup_t	walkerGroups[TEAM_NUM_TEAMS][MAX_GROUPS];
static float			walkerTeamChat[TEAM_NUM_TEAMS];
static float			walkerNextThink;
static int				walkerBeaconOwner[16];			// the owners seen at the last think
static int				walkerOpening[TEAM_NUM_TEAMS][16];	// the start: bots for each beacon until it is taken
static qboolean			walkerOpeningSet[TEAM_NUM_TEAMS];
static qboolean			walkerBeaconThreat[TEAM_NUM_TEAMS][16];	// enemies near an own beacon at the last think

/*
=================
helpers
=================
*/
static gclient_t *WB_LiveClient( int number ) {
	gclient_t	*client;

	if ( number < 0 || number >= level.maxclients ) {
		return NULL;
	}
	client = &level.clients[number];
	if ( client->pers.connected != CON_CONNECTED || client->sess.sessionTeam == TEAM_SPECTATOR
		|| client->ps.stats[STAT_HEALTH] <= 0 || client->ps.pm_type != PM_NORMAL ) {
		return NULL;
	}
	return client;
}

static int WB_Role( gclient_t *client ) {
	int		type = G_RobotCurrent( client )->type;

	if ( type == ROBOT_STRIZH ) {
		return WROLE_SCOUT;
	}
	return type == ROBOT_MOLOT ? WROLE_TANK : WROLE_FIGHTER;
}

static float WB_StructureShare( gclient_t *client ) {
	return client->ps.stats[STAT_MAX_HEALTH] > 0
		? (float)client->ps.stats[STAT_HEALTH] / client->ps.stats[STAT_MAX_HEALTH] : 1;
}

static qboolean WB_Enemies( gclient_t *one, gclient_t *other ) {
	if ( one == other ) {
		return qfalse;
	}
	if ( g_gametype.integer >= GT_TEAM ) {
		return one->sess.sessionTeam != other->sess.sessionTeam;
	}
	return qtrue;
}

static float WB_FlatDistance( vec3_t one, vec3_t other ) {
	vec3_t	delta;

	VectorSubtract( one, other, delta );
	delta[2] = 0;
	return VectorLength( delta );
}

// the cosine between the way the client looks (yaw) and the way to a point
static float WB_FacingCos( gclient_t *client, vec3_t point ) {
	vec3_t	forward, way, angles;

	VectorSet( angles, 0, client->ps.viewangles[YAW], 0 );
	AngleVectors( angles, forward, NULL, NULL );
	VectorSubtract( point, client->ps.origin, way );
	way[2] = 0;
	if ( VectorNormalize( way ) < 1 ) {
		return 1;
	}
	return DotProduct( forward, way );
}

// g_botTactics: 0 - no team, 1 - both (the default), 2 - red only, 3 - blue only (to
// compare the tactics with the old bots in one battle)
static qboolean WB_TeamUses( int team ) {
	switch ( g_botTactics.integer ) {
	case 0:		return qfalse;
	case 2:		return team == TEAM_RED || g_gametype.integer < GT_TEAM;
	case 3:		return team == TEAM_BLUE || g_gametype.integer < GT_TEAM;
	}
	return qtrue;
}

// the skill the tactics see: 1 (the old bot) where they are off
static float WB_Skill( bot_state_t *bs ) {
	if ( !WB_TeamUses( level.clients[bs->client].sess.sessionTeam ) ) {
		return 1;
	}
	return bs->settings.skill;
}

float BotWalkerSkill( bot_state_t *bs ) {
	return WB_Skill( bs );
}

static walkerBot_t *WB_State( bot_state_t *bs ) {
	walkerBot_t	*state = &walkerBots[bs->client];
	int			spawnCount = bs->cur_ps.persistant[PERS_SPAWN_COUNT];

	if ( state->spawnCount != spawnCount ) {
		// a new life: what the last one did is over (the coordinator keeps its beacon)
		state->spawnCount = spawnCount;
		state->retreatReason = RETREAT_NONE;
		state->retreatSaid = RETREAT_NONE;
		state->flankSide = 0;
		state->retreatTime = 0;
	}
	return state;
}

/*
=================
WB_Profile

what the weapons of a robot do to a target (NULL: no armour)
=================
*/
static void WB_Profile( gclient_t *client, gclient_t *target, walkerProfile_t *profile ) {
	battleRobot_t	*robot = G_RobotCurrent( client );
	int				armour = 0, slot, pass;
	float			bestDps = 0, workAll = 0, workPassing = 0;

	memset( profile, 0, sizeof( *profile ) );
	if ( target ) {
		battleRobot_t	*other = G_RobotCurrent( target );
		armour = BG_RobotArmor( other->type, other->level );
	}
	for ( pass = 0; pass < 2; pass++ ) {
		for ( slot = 0; slot < ROBOT_MAX_SLOTS && slot < bg_robots[robot->type].numSlots; slot++ ) {
			int		weapon = robot->weapons[slot].type, damage, interval;
			float	range, passed, dps;

			if ( weapon < 0 || weapon >= RWEAPON_COUNT ) {
				continue;
			}
			damage = BG_WeaponDamage( weapon, robot->weapons[slot].level );
			interval = BG_WeaponInterval( weapon, robot->weapons[slot].level );
			if ( interval <= 0 ) {
				interval = 1000;
			}
			range = bg_robotWeapons[weapon].range * ROBOT_UNITS_PER_METRE;
			passed = damage > 0 ? (float)BG_ArmorHit( damage, armour ) / damage : 0;
			dps = (float)BG_ArmorHit( damage, armour ) * 1000 / interval;
			if ( pass == 0 ) {
				profile->shieldDps += (float)damage * 1000 / interval;
				profile->armourDps += dps;
				if ( range > profile->reach ) {
					profile->reach = range;
				}
				if ( !workAll || range < workAll ) {
					workAll = range;
				}
				// a weapon the armour stops (OSA on MOLOT: 48 %) does not set the distance
				if ( passed >= 0.6f && ( !workPassing || range < workPassing ) ) {
					workPassing = range;
				}
			} else if ( dps > bestDps ) {
				bestDps = dps;
				profile->shellSpeed = bg_robotWeapons[weapon].projectileSpeed > 0
					? bg_robotWeapons[weapon].projectileSpeed * ROBOT_UNITS_PER_METRE : 0;
			}
		}
	}
	profile->work = workPassing ? workPassing : workAll;
}

// seconds my robot needs to destroy the target, all hits
static float WB_TimeToKill( gclient_t *client, gclient_t *target ) {
	walkerProfile_t	profile;
	float			shield = target->ps.stats[STAT_SHIELD] * ROBOT_HEALTH_SCALE;
	float			structure = target->ps.stats[STAT_HEALTH] * ROBOT_HEALTH_SCALE;

	WB_Profile( client, target, &profile );
	if ( profile.shieldDps <= 0 || profile.armourDps <= 0 ) {
		return 999;
	}
	return shield / profile.shieldDps + structure / profile.armourDps;
}

/*
=================
BotWalkerAttackDistance

the distance a robot keeps from its enemy (units); fallback - the old one (40 % of the
longest range), for the bots below skill 3
=================
*/
float BotWalkerAttackDistance( bot_state_t *bs, float fallback ) {
	gclient_t		*me = &level.clients[bs->client], *enemy;
	walkerProfile_t	profile;
	float			distance, share;
	int				role;

	if ( WB_Skill( bs ) < 3 ) {
		return fallback;
	}
	enemy = bs->enemy >= 0 && bs->enemy < MAX_CLIENTS ? WB_LiveClient( bs->enemy ) : NULL;
	WB_Profile( me, enemy, &profile );
	if ( profile.work <= 0 ) {
		return fallback;
	}
	role = WB_Role( me );
	share = role == WROLE_SCOUT ? 0.7f : ( role == WROLE_TANK ? 0.75f : 0.5f );
	distance = profile.work * share;
	if ( enemy ) {
		float	enemyReach = G_RobotReach( enemy );

		// mine reach farther: stay out of his
		if ( profile.work >= enemyReach * 1.2f ) {
			float	kite = ( enemyReach + profile.work ) * 0.5f;

			if ( kite > profile.work * 0.92f ) {
				kite = profile.work * 0.92f;
			}
			if ( kite > distance ) {
				distance = kite;
			}
		}
		// shells hardly hit a scout far away
		if ( profile.shellSpeed > 0 && G_RobotCurrent( enemy )->type == ROBOT_STRIZH && distance > profile.work * 0.5f ) {
			distance = profile.work * 0.5f;
		}
	}
	if ( distance < 140 ) {
		distance = 140;
	} else if ( distance > 4000 ) {
		distance = 4000;
	}
	return distance;
}

/*
=================
BotWalkerShellSpeed

units per second of the shells of the main weapon against the enemy, 0 - instant
(the aim leads by it)
=================
*/
float BotWalkerShellSpeed( bot_state_t *bs ) {
	walkerProfile_t	profile;
	gclient_t		*enemy;

	if ( WB_Skill( bs ) < 2 ) {
		return 0;
	}
	enemy = bs->enemy >= 0 && bs->enemy < MAX_CLIENTS ? WB_LiveClient( bs->enemy ) : NULL;
	WB_Profile( &level.clients[bs->client], enemy, &profile );
	return profile.shellSpeed;
}

/*
=================
BotWalkerFindEnemy

the best visible enemy by the score; a new one only when it is better by a third.
Returns qtrue when the enemy changed (as BotFindEnemy)
=================
*/
static float WB_TargetScore( bot_state_t *bs, gclient_t *me, int number, gclient_t *target, float distance, float reach ) {
	walkerBot_t	*state = &walkerBots[bs->client];
	float		score, timeToKill;
	int			other, hunters = 0;

	timeToKill = WB_TimeToKill( me, target );
	score = 10.0f / ( 2 + timeToKill );
	score /= 1 + distance / 2500;
	// it fires at me
	if ( target->ps.eFlags & EF_FIRING && WB_FacingCos( target, me->ps.origin ) > 0.9f ) {
		score *= 1.4f;
	}
	// its back or side to me: the shield does not cover
	if ( WB_FacingCos( target, me->ps.origin ) < 0 ) {
		score *= 1.3f;
	}
	// out of the range of my weapons
	if ( distance > reach ) {
		score *= 0.6f;
	}
	// on a beacon
	if ( g_gametype.integer == GT_BEACONS ) {
		int		index;

		for ( index = 0; index < G_NumBeacons(); index++ ) {
			gentity_t	*beacon = G_Beacon( index );
			if ( WB_FlatDistance( beacon->s.origin, target->ps.origin ) < beacon->s.origin2[0] ) {
				score *= 1.3f;
				break;
			}
		}
	}
	// the common target of the group
	if ( state->group >= 0 && g_gametype.integer >= GT_TEAM ) {
		walkerGroup_t	*group = &walkerGroups[me->sess.sessionTeam][state->group];
		if ( group->focus == number ) {
			score *= 1.6f;
		}
	}
	// not all on one (free for all: on a human too)
	for ( other = 0; other < MAX_CLIENTS; other++ ) {
		if ( other != bs->client && botstates[other] && botstates[other]->inuse && botstates[other]->enemy == number ) {
			hunters++;
		}
	}
	if ( g_gametype.integer < GT_TEAM && hunters >= 2 ) {
		score *= 0.6f;
	}
	return score;
}

int BotWalkerFindEnemy( bot_state_t *bs, int curenemy ) {
	gclient_t		*me = &level.clients[bs->client];
	walkerProfile_t	profile;
	float			alertness, sight, bestScore = 0, currentScore = 0;
	int				number, best = -1;
	qboolean		hurt;

	alertness = trap_Characteristic_BFloat( bs->character, CHARACTERISTIC_ALERTNESS, 0, 1 );
	hurt = bs->lasthealth > bs->inventory[INVENTORY_HEALTH];
	bs->lasthealth = bs->inventory[INVENTORY_HEALTH];
	WB_Profile( me, NULL, &profile );
	sight = 900 + alertness * 4000;
	if ( sight < profile.reach * 1.3f ) {
		sight = profile.reach * 1.3f;
	}
	for ( number = 0; number < level.maxclients && number < MAX_CLIENTS; number++ ) {
		gclient_t			*target;
		aas_entityinfo_t	entinfo;
		float				distance, score, fov;

		if ( number == bs->client ) {
			continue;
		}
		target = WB_LiveClient( number );
		if ( !target || !WB_Enemies( me, target ) ) {
			continue;
		}
		BotEntityInfo( number, &entinfo );
		if ( !entinfo.valid || EntityIsDead( &entinfo ) ) {
			continue;
		}
		distance = Distance( me->ps.origin, target->ps.origin );
		if ( distance > sight ) {
			continue;
		}
		fov = ( hurt || EntityIsShooting( &entinfo ) || number == curenemy ) ? 360 : 200;
		if ( BotEntityVisible( bs->entitynum, bs->eye, bs->viewangles, fov, number ) <= 0 ) {
			continue;
		}
		score = WB_TargetScore( bs, me, number, target, distance, profile.work > 0 ? profile.work : profile.reach );
		if ( number == curenemy ) {
			currentScore = score;
		}
		if ( score > bestScore ) {
			bestScore = score;
			best = number;
		}
	}
	if ( best < 0 || best == curenemy ) {
		return qfalse;
	}
	if ( curenemy >= 0 && currentScore > 0 && bestScore < currentScore * 1.3f ) {
		return qfalse;
	}
	bs->enemy = best;
	bs->enemysight_time = curenemy >= 0 ? FloatTime() - 2 : FloatTime();
	bs->enemysuicide = qfalse;
	bs->enemydeath_time = 0;
	bs->enemyvisible_time = FloatTime();
	return qtrue;
}

/*
=================
BotWalkerAggression

over 50 the bot fights or chases, under it retreats (BotWantsToRetreat / Chase)
=================
*/
static int WB_Threats( bot_state_t *bs, gclient_t *me, int *allies ) {
	int		number, threats = 0;

	*allies = 0;
	for ( number = 0; number < level.maxclients; number++ ) {
		gclient_t	*other = WB_LiveClient( number );

		if ( !other || other == me ) {
			continue;
		}
		if ( !WB_Enemies( me, other ) ) {
			if ( Distance( other->ps.origin, me->ps.origin ) < 1000 ) {
				( *allies )++;
			}
			continue;
		}
		if ( Distance( other->ps.origin, me->ps.origin ) > G_RobotReach( other ) || WB_FacingCos( other, me->ps.origin ) < 0.8f ) {
			continue;
		}
		if ( BotEntityVisible( bs->entitynum, bs->eye, bs->viewangles, 360, number ) > 0 ) {
			threats++;
		}
	}
	return threats;
}

float BotWalkerAggression( bot_state_t *bs ) {
	gclient_t	*me = &level.clients[bs->client], *enemy;
	walkerBot_t	*state = WB_State( bs );
	float		share = WB_StructureShare( me ), threshold;
	int			role, threats, allies;

	if ( WB_Skill( bs ) < 2 ) {
		return bs->inventory[INVENTORY_HEALTH] < 30 ? 20 : 80;		// as before 03.12.2026
	}
	role = WB_Role( me );
	threshold = role == WROLE_SCOUT ? 0.5f : ( role == WROLE_TANK ? 0.2f : 0.35f );
	threats = WB_Threats( bs, me, &allies );
	enemy = bs->enemy >= 0 && bs->enemy < MAX_CLIENTS ? WB_LiveClient( bs->enemy ) : NULL;
	// badly damaged: away, unless the enemy is in a worse state and alone
	if ( share < threshold && ( threats >= 2 || !enemy || WB_StructureShare( enemy ) > share + 0.1f ) ) {
		state->retreatReason = RETREAT_STRUCTURE;
		return 20;
	}
	// outnumbered (the tank holds)
	if ( WB_Skill( bs ) >= 3 && role != WROLE_TANK && threats >= 2 && threats > allies + 1 ) {
		state->retreatReason = RETREAT_OUTNUMBERED;
		return 30;
	}
	// a big shield is down: out of sight until it is back (4 s without hits, 12 % a second)
	if ( WB_Skill( bs ) >= 4 && me->ps.stats[STAT_MAX_SHIELD] * 4 >= me->ps.stats[STAT_MAX_HEALTH] ) {
		if ( me->ps.stats[STAT_SHIELD] <= 0 && share < 0.9f ) {
			state->retreatReason = RETREAT_SHIELD;
		}
		if ( state->retreatReason == RETREAT_SHIELD ) {
			if ( me->ps.stats[STAT_SHIELD] < me->ps.stats[STAT_MAX_SHIELD] * 0.6f ) {
				return 35;
			}
		}
	}
	state->retreatReason = RETREAT_NONE;
	return 80;
}

/*
=================
BotWalkerRetreatGoal

where to go out of the fight: the nearest team mate farther from the enemy, else a spawn
point or a beacon far from the enemy (kept 2 s)
=================
*/
int BotWalkerRetreatGoal( bot_state_t *bs, bot_goal_t *goal ) {
	gclient_t	*me = &level.clients[bs->client];
	walkerBot_t	*state = WB_State( bs );
	vec3_t		enemyOrigin, best;
	float		bestScore = -999999, myDistance;
	int			number, area;
	qboolean	found = qfalse;

	if ( WB_Skill( bs ) < 3 || bs->enemy < 0 ) {
		return qfalse;
	}
	if ( state->retreatTime > FloatTime() && state->retreatArea ) {
		VectorCopy( state->retreatPoint, best );
		area = state->retreatArea;
	} else {
		if ( bs->enemy < MAX_CLIENTS && WB_LiveClient( bs->enemy ) ) {
			VectorCopy( level.clients[bs->enemy].ps.origin, enemyOrigin );
		} else {
			VectorCopy( bs->lastenemyorigin, enemyOrigin );
		}
		myDistance = Distance( me->ps.origin, enemyOrigin );
		// a team mate farther from the enemy
		if ( g_gametype.integer >= GT_TEAM ) {
			for ( number = 0; number < level.maxclients; number++ ) {
				gclient_t	*mate = WB_LiveClient( number );
				float		score;

				if ( !mate || mate == me || WB_Enemies( me, mate ) ) {
					continue;
				}
				if ( Distance( mate->ps.origin, enemyOrigin ) < myDistance + 200 ) {
					continue;
				}
				score = -Distance( mate->ps.origin, me->ps.origin );
				if ( score > bestScore ) {
					bestScore = score;
					VectorCopy( mate->ps.origin, best );
					found = qtrue;
				}
			}
		}
		// a spawn point or a beacon far from the enemy
		if ( !found ) {
			for ( number = MAX_CLIENTS; number < level.num_entities; number++ ) {
				gentity_t	*ent = &g_entities[number];
				float		score, away, travel;

				if ( !ent->inuse || !ent->classname ) {
					continue;
				}
				if ( Q_stricmp( ent->classname, "info_player_deathmatch" ) && Q_stricmp( ent->classname, "team_CTF_redspawn" )
					&& Q_stricmp( ent->classname, "team_CTF_bluespawn" ) && Q_stricmp( ent->classname, "team_beacon" ) ) {
					continue;
				}
				away = Distance( ent->s.origin, enemyOrigin );
				travel = Distance( ent->s.origin, me->ps.origin );
				if ( away < myDistance + 400 || travel > 3000 ) {
					continue;
				}
				score = away - travel * 0.7f;
				if ( score > bestScore ) {
					bestScore = score;
					VectorCopy( ent->s.origin, best );
					found = qtrue;
				}
			}
		}
		if ( !found ) {
			return qfalse;
		}
		best[2] += 24;
		area = BotPointAreaNum( best );
		if ( !area || !trap_AAS_AreaReachability( area ) ) {
			return qfalse;
		}
		VectorCopy( best, state->retreatPoint );
		state->retreatArea = area;
		state->retreatTime = FloatTime() + 2;
	}
	memset( goal, 0, sizeof( bot_goal_t ) );
	VectorCopy( best, goal->origin );
	goal->areanum = area;
	VectorSet( goal->mins, -48, -48, -48 );
	VectorSet( goal->maxs, 48, 48, 48 );
	goal->entitynum = -1;
	goal->flags = GFL_ROAM;
	return qtrue;
}

/*
=================
BotWalkerFlankSide

the enemy looks away (at somebody else): go round to its back, where the shield does not
cover. The side for BotAttackMove: +1 along sideward (to the right), -1 against it, 0 no
=================
*/
int BotWalkerFlankSide( bot_state_t *bs, vec3_t sideward ) {
	gclient_t	*me = &level.clients[bs->client], *enemy;
	walkerBot_t	*state = WB_State( bs );
	vec3_t		forward, angles;
	float		facing;
	int			side;

	enemy = bs->enemy >= 0 && bs->enemy < MAX_CLIENTS ? WB_LiveClient( bs->enemy ) : NULL;
	if ( WB_Skill( bs ) < 4 || !enemy || WB_Role( me ) == WROLE_TANK ) {
		state->flankSide = 0;
		return 0;
	}
	facing = WB_FacingCos( enemy, me->ps.origin );
	if ( facing > 0.5f || facing < -0.3f ) {
		state->flankSide = 0;		// it looks at me, or I am behind it already
		return 0;
	}
	VectorSet( angles, 0, enemy->ps.viewangles[YAW], 0 );
	AngleVectors( angles, forward, NULL, NULL );
	side = DotProduct( sideward, forward ) < 0 ? 1 : -1;
	if ( state->flankSide != side ) {
		state->flankSide = side;
		if ( g_gametype.integer >= GT_TEAM && random() < 0.5f ) {
			BotWalkerChat( bs, side > 0 ? "Flanking right!" : "Flanking left!", qfalse );
		}
	}
	return side;
}

/*
=================
BotWalkerAbility

the ability of the robot (the space key: upmove > 0). The dash of STRIZH: out of the fight
(the retreat), or to a far beacon keeping one charge
=================
*/
static void WB_UseAbility( bot_state_t *bs, int keepCharges ) {
	walkerBot_t	*state = WB_State( bs );

	if ( bs->cur_ps.ammo[ABILITY_AMMO_TYPE] != ABILITY_DASH || bs->cur_ps.ammo[ABILITY_AMMO_TIME] > 0
		|| bs->cur_ps.ammo[ABILITY_AMMO_CHARGES] <= keepCharges || state->abilityTime > FloatTime() - 1.3f ) {
		return;
	}
	if ( VectorLength( bs->cur_ps.velocity ) < 30 ) {
		return;		// standing: the dash goes forward, maybe into the enemy
	}
	state->abilityTime = FloatTime();
	trap_EA_Jump( bs->client );
}

void BotWalkerEscapeAbility( bot_state_t *bs ) {
	if ( WB_Skill( bs ) >= 3 ) {
		WB_UseAbility( bs, 0 );
	}
}

void BotWalkerTravelAbility( bot_state_t *bs, bot_goal_t *goal ) {
	walkerBot_t	*state = WB_State( bs );

	if ( WB_Skill( bs ) < 4 || g_gametype.integer != GT_BEACONS || state->beacon < 0 || state->defend ) {
		return;
	}
	if ( WB_FlatDistance( bs->origin, goal->origin ) < 700 ) {
		return;
	}
	WB_UseAbility( bs, 1 );
}

/*
=================
BotWalkerBeacon

the beacon the coordinator gave the bot (-1 none), defend - keep it from its edge
=================
*/
int BotWalkerBeacon( bot_state_t *bs, qboolean *defend ) {
	walkerBot_t	*state = &walkerBots[bs->client];

	if ( state->beacon < 0 || state->beacon >= G_NumBeacons() || state->assignTime < FloatTime() - 3 ) {
		return -1;
	}
	*defend = state->defend;
	return state->beacon;
}

/*
=================
BotWalkerChaseAllowed

a leash: not after an enemy far from the own beacon (beacons) or from the group (team)
=================
*/
int BotWalkerChaseAllowed( bot_state_t *bs ) {
	walkerBot_t	*state = &walkerBots[bs->client];
	gclient_t	*me = &level.clients[bs->client];

	if ( bs->enemy < 0 ) {
		return qtrue;
	}
	{
		vec3_t	centre;
		float	radius;

		if ( BotWalkerHoldCircle( bs, centre, &radius ) ) {
			return qfalse;		// 03.12.2026: the capture goes only in the circle
		}
	}
	if ( g_gametype.integer == GT_BEACONS && state->beacon >= 0 && state->beacon < G_NumBeacons() ) {
		gentity_t	*beacon = G_Beacon( state->beacon );
		float		leash = beacon->s.origin2[0] * 6;

		if ( leash < 1500 ) {
			leash = 1500;
		}
		return WB_FlatDistance( bs->lastenemyorigin, beacon->s.origin ) < leash;
	}
	if ( g_gametype.integer == GT_TEAM && state->group >= 0 ) {
		walkerGroup_t	*group = &walkerGroups[me->sess.sessionTeam][state->group];
		if ( group->members >= 2 ) {
			return WB_FlatDistance( bs->lastenemyorigin, group->centre ) < 2000;
		}
	}
	return qtrue;
}

/*
=================
BotWalkerFollowGoal

the team game: a member of a group keeps near its leader (40..100 m); the leader goes on
=================
*/
int BotWalkerFollowGoal( bot_state_t *bs, bot_goal_t *goal ) {
	walkerBot_t		*state = &walkerBots[bs->client];
	gclient_t		*me = &level.clients[bs->client], *leader;
	walkerGroup_t	*group;
	vec3_t			point;
	int				area;

	if ( g_gametype.integer != GT_TEAM || state->group < 0 ) {
		return qfalse;
	}
	group = &walkerGroups[me->sess.sessionTeam][state->group];
	if ( group->leader < 0 || group->leader == bs->client ) {
		return qfalse;
	}
	leader = WB_LiveClient( group->leader );
	if ( !leader || Distance( leader->ps.origin, me->ps.origin ) < 450 ) {
		return qfalse;
	}
	VectorCopy( leader->ps.origin, point );
	point[2] += 24;
	area = BotPointAreaNum( point );
	if ( !area || !trap_AAS_AreaReachability( area ) ) {
		return qfalse;
	}
	memset( goal, 0, sizeof( bot_goal_t ) );
	VectorCopy( point, goal->origin );
	goal->areanum = area;
	VectorSet( goal->mins, -64, -64, -64 );
	VectorSet( goal->maxs, 64, 64, 64 );
	goal->entitynum = -1;
	goal->flags = GFL_ROAM;
	trap_BotPushGoal( bs->gs, goal );
	return qtrue;
}

/*
=================
BotWalkerChat

a short message to the team (all in "free for all"), now and then: a gap between the
messages of a team and of one bot; urgent ones wait half the gap
=================
*/
void BotWalkerChat( bot_state_t *bs, const char *text, qboolean urgent ) {
	walkerBot_t	*state = &walkerBots[bs->client];
	gclient_t	*me = &level.clients[bs->client];
	int			team = g_gametype.integer >= GT_TEAM ? me->sess.sessionTeam : TEAM_FREE;
	float		gap = g_gametype.integer >= GT_TEAM ? CHAT_TEAM_GAP : CHAT_ALL_GAP;
	char		line[MAX_SAY_TEXT];

	if ( bot_nochat.integer || !g_botChat.integer || level.intermissiontime ) {
		return;
	}
	if ( urgent ) {
		gap *= 0.5f;
	}
	if ( walkerTeamChat[team] > FloatTime() - gap || state->chatTime > FloatTime() - CHAT_BOT_GAP ) {
		return;
	}
	walkerTeamChat[team] = FloatTime();
	state->chatTime = FloatTime();
	Q_strncpyz( line, text, sizeof( line ) );
	if ( team == TEAM_FREE ) {
		trap_EA_Say( bs->client, line );
	} else {
		trap_EA_SayTeam( bs->client, line );
	}
}

/*
=================
the coordinator: beacons
=================
*/
typedef struct {
	int		beacon;
	int		capacity;
	float	priority;
	qboolean defend;
} walkerSlot_t;

static char WB_Letter( int index ) {
	return 'A' + G_Beacon( index )->s.modelindex2;
}

/*
=================
WB_OpeningPlan

the start of a team: one bot to each of the two beacons nearest to it, the rest (two or
three) to the central one (nearest to the middle of all the beacons)
=================
*/
static void WB_OpeningPlan( int team, int numBots, vec3_t teamCentre, int count ) {
	vec3_t	middle;
	int		index, central = 0, home[2] = { -1, -1 }, central_bots, extra, side;
	float	best = 999999;

	memset( walkerOpening[team], 0, sizeof( walkerOpening[team] ) );
	walkerOpeningSet[team] = qtrue;
	if ( numBots <= 0 || count <= 0 ) {
		return;
	}
	VectorClear( middle );
	for ( index = 0; index < count; index++ ) {
		VectorAdd( middle, G_Beacon( index )->s.origin, middle );
	}
	VectorScale( middle, 1.0f / count, middle );
	for ( index = 0; index < count; index++ ) {
		float	distance = WB_FlatDistance( G_Beacon( index )->s.origin, middle );
		if ( distance < best ) {
			best = distance;
			central = index;
		}
	}
	for ( side = 0; side < 2; side++ ) {
		best = 999999;
		for ( index = 0; index < count; index++ ) {
			float	distance;

			if ( index == central || index == home[0] ) {
				continue;
			}
			distance = WB_FlatDistance( G_Beacon( index )->s.origin, teamCentre );
			if ( distance < best ) {
				best = distance;
				home[side] = index;
			}
		}
	}
	if ( numBots == 1 ) {
		walkerOpening[team][home[0] >= 0 ? home[0] : central] = 1;
		return;
	}
	if ( numBots == 2 ) {
		walkerOpening[team][central] = 1;
		walkerOpening[team][home[0] >= 0 ? home[0] : central]++;
		return;
	}
	central_bots = numBots - 2 > 3 ? 3 : numBots - 2;
	walkerOpening[team][central] = central_bots;
	extra = numBots - central_bots;
	for ( side = 0; extra > 0; side = !side, extra-- ) {
		walkerOpening[team][home[side] >= 0 ? home[side] : central]++;
	}
}

/*
=================
BotWalkerHoldCircle

the bot takes its beacon (or keeps it with an enemy in the circle) and is at it: in a
fight it stays inside the circle - the capture goes only while it is there
=================
*/
int BotWalkerHoldCircle( bot_state_t *bs, vec3_t centre, float *radius ) {
	walkerBot_t	*state = &walkerBots[bs->client];
	gentity_t	*beacon;
	int			team = level.clients[bs->client].sess.sessionTeam;
	float		control;
	qboolean	enemyOn;

	if ( g_gametype.integer != GT_BEACONS || WB_Skill( bs ) < 2 || state->beacon < 0 || state->beacon >= G_NumBeacons()
		|| state->assignTime < FloatTime() - 3 ) {
		return qfalse;
	}
	beacon = G_Beacon( state->beacon );
	control = team == TEAM_RED ? -beacon->s.angles2[0] : beacon->s.angles2[0];
	enemyOn = ( beacon->s.generic1 & ( team == TEAM_RED ? 2 : 1 ) ) != 0;
	if ( !( ( !state->defend && control < 0.99f ) || ( state->defend && enemyOn ) ) ) {
		return qfalse;
	}
	*radius = beacon->s.origin2[0];
	if ( WB_FlatDistance( bs->origin, beacon->s.origin ) > *radius * 1.3f ) {
		return qfalse;		// not there yet
	}
	VectorCopy( beacon->s.origin, centre );
	return qtrue;
}

/*
=================
BotWalkerTravelGoal

the bot has to take a beacon and is not in its circle yet (or keeps one and is far from
it): in a fight it goes on to the beacon firing on the move - the robots see each other
across the whole field, and stopping to fight it never got there (03.12.2026: a home
beacon taken 110 s after the start)
=================
*/
int BotWalkerTravelGoal( bot_state_t *bs, bot_goal_t *goal ) {
	walkerBot_t	*state = &walkerBots[bs->client];
	gentity_t	*beacon;
	int			team = level.clients[bs->client].sess.sessionTeam, area;
	float		control, radius, distance;
	vec3_t		point;

	if ( g_gametype.integer != GT_BEACONS || WB_Skill( bs ) < 2 || state->beacon < 0 || state->beacon >= G_NumBeacons()
		|| state->assignTime < FloatTime() - 3 ) {
		return qfalse;
	}
	beacon = G_Beacon( state->beacon );
	radius = beacon->s.origin2[0];
	control = team == TEAM_RED ? -beacon->s.angles2[0] : beacon->s.angles2[0];
	distance = WB_FlatDistance( bs->origin, beacon->s.origin );
	if ( state->defend ? distance < radius * 3 : ( control >= 0.99f || distance < radius * 0.9f ) ) {
		return qfalse;
	}
	// a close enemy: fight it where it is
	if ( bs->enemy >= 0 && bs->enemy < MAX_CLIENTS && WB_LiveClient( bs->enemy )
		&& Distance( level.clients[bs->enemy].ps.origin, bs->origin ) < 500 ) {
		return qfalse;
	}
	VectorCopy( beacon->s.origin, point );
	point[2] += 24;
	area = BotPointAreaNum( point );
	if ( !area || !trap_AAS_AreaReachability( area ) ) {
		return qfalse;
	}
	memset( goal, 0, sizeof( bot_goal_t ) );
	VectorCopy( point, goal->origin );
	goal->areanum = area;
	VectorSet( goal->mins, -32, -32, -32 );
	VectorSet( goal->maxs, 32, 32, 32 );
	goal->entitynum = -1;
	goal->flags = GFL_ROAM;
	return qtrue;
}

static void WB_BeaconsThink( int team ) {
	int				count = G_NumBeacons(), index, number, owned = 0, numSlots = 0, numBots = 0;
	int				bots[MAX_CLIENTS], enemiesNear[16], friendsNear[16], target = -1;
	float			control[16], targetScore = 999999;
	walkerSlot_t	slots[32];
	vec3_t			centre;
	qboolean		taken[MAX_CLIENTS], opening;

	if ( count <= 0 ) {
		return;
	}
	if ( count > 16 ) {
		count = 16;
	}
	VectorClear( centre );
	for ( number = 0; number < level.maxclients; number++ ) {
		gclient_t	*client = WB_LiveClient( number );

		if ( !client || client->sess.sessionTeam != team ) {
			continue;
		}
		VectorAdd( centre, client->ps.origin, centre );
		if ( botstates[number] && botstates[number]->inuse ) {
			bots[numBots++] = number;
		}
	}
	if ( !numBots ) {
		return;
	}
	VectorScale( centre, 1.0f / numBots, centre );
	for ( index = 0; index < count; index++ ) {
		gentity_t	*beacon = G_Beacon( index );
		float		radius = beacon->s.origin2[0];

		control[index] = team == TEAM_RED ? -beacon->s.angles2[0] : beacon->s.angles2[0];
		if ( control[index] >= 0.99f ) {
			owned++;
		}
		enemiesNear[index] = friendsNear[index] = 0;
		for ( number = 0; number < level.maxclients; number++ ) {
			gclient_t	*client = WB_LiveClient( number );

			if ( !client || WB_FlatDistance( client->ps.origin, beacon->s.origin ) > radius * 2.5f ) {
				continue;
			}
			if ( client->sess.sessionTeam == team ) {
				friendsNear[index]++;
			} else {
				enemiesNear[index]++;
			}
		}
	}
	// 03.12.2026: the start - each to its nearest own beacon, two or three to the central
	// one; they stay until the beacon is taken (or the enemy took it, or 90 s)
	if ( !walkerOpeningSet[team] ) {
		WB_OpeningPlan( team, numBots, centre, count );
	}
	opening = qfalse;
	for ( index = 0; index < count; index++ ) {
		if ( walkerOpening[team][index] <= 0 ) {
			continue;
		}
		if ( control[index] >= 0.99f || G_Beacon( index )->s.modelindex == ( team == TEAM_RED ? TEAM_BLUE : TEAM_RED )
			|| level.time - level.startTime > 90000 ) {
			walkerOpening[team][index] = 0;		// taken (or lost): the bots are free
			continue;
		}
		slots[numSlots].beacon = index;
		slots[numSlots].capacity = walkerOpening[team][index];
		slots[numSlots].priority = 5;
		slots[numSlots].defend = qfalse;
		numSlots++;
		opening = qtrue;
	}
	{
		// the weakest beacon that is not ours: fewest enemies near, nearest to the team
		for ( index = 0; index < count; index++ ) {
			float	score;

			if ( control[index] >= 0.99f ) {
				continue;
			}
			score = enemiesNear[index] * 2 + Distance( G_Beacon( index )->s.origin, centre ) / 1000;
			if ( score < targetScore ) {
				targetScore = score;
				target = index;
			}
		}
		for ( index = 0; index < count; index++ ) {
			walkerSlot_t	*slot = &slots[numSlots];

			if ( walkerOpening[team][index] > 0 ) {
				continue;		// the start plan has it
			}
			slot->beacon = index;
			slot->defend = control[index] >= 0.99f;
			// being taken by us: who is on it stays to the end (8 s for a free one)
			if ( !slot->defend && control[index] > 0.05f && friendsNear[index] > 0 ) {
				slot->capacity = friendsNear[index] > 3 ? 3 : friendsNear[index];
				slot->priority = 2.8f;
				numSlots++;
				continue;
			}
			if ( owned > count / 2 ) {
				// a majority: keep it, one beacon more with two
				if ( slot->defend ) {
					slot->capacity = enemiesNear[index] ? ( enemiesNear[index] + 1 > 2 ? 2 : enemiesNear[index] + 1 ) : 1;
					slot->priority = enemiesNear[index] ? 3 : 1;
				} else {
					slot->capacity = index == target ? 2 : 0;
					slot->priority = 2;
				}
			} else {
				// no majority: together at the weakest, one keeps an own beacon, the free ones by one
				if ( slot->defend ) {
					slot->capacity = 1;
					slot->priority = enemiesNear[index] ? 2.5f : 1.5f;
				} else if ( index == target ) {
					slot->capacity = 3;
					slot->priority = 3;
				} else {
					slot->capacity = control[index] > -0.99f ? 1 : 0;
					slot->priority = 1.5f;
				}
			}
			if ( slot->capacity > 0 ) {
				numSlots++;
			}
		}
		// the rest of the bots: with the attack
		if ( target >= 0 && numSlots < 32 && !opening ) {
			slots[numSlots].beacon = target;
			slots[numSlots].capacity = MAX_CLIENTS;
			slots[numSlots].priority = 0.5f;
			slots[numSlots].defend = qfalse;
			numSlots++;
		}
	}
	// the bots to the slots, the best pair first
	memset( taken, 0, sizeof( taken ) );
	for ( ;; ) {
		int		bestBot = -1, bestSlot = -1, pick, slotIndex;
		float	bestScore = -999999;

		for ( pick = 0; pick < numBots; pick++ ) {
			gclient_t	*client;
			int			role;

			if ( taken[pick] ) {
				continue;
			}
			client = &level.clients[bots[pick]];
			role = WB_Role( client );
			for ( slotIndex = 0; slotIndex < numSlots; slotIndex++ ) {
				walkerSlot_t	*slot = &slots[slotIndex];
				float			score, weight;

				if ( slot->capacity <= 0 ) {
					continue;
				}
				weight = role == WROLE_SCOUT ? 0.15f : ( role == WROLE_TANK ? 0.5f : 0.33f );
				score = slot->priority * 1000 - Distance( client->ps.origin, G_Beacon( slot->beacon )->s.origin ) * weight;
				if ( role == WROLE_TANK && slot->defend ) {
					score += 300;
				}
				if ( role == WROLE_SCOUT ) {
					score += slot->defend ? -200 : ( control[slot->beacon] > -0.99f ? 300 : 0 );
				}
				if ( walkerBots[bots[pick]].beacon == slot->beacon ) {
					score += 250;		// keeps its beacon: no running to and fro
				}
				if ( score > bestScore ) {
					bestScore = score;
					bestBot = pick;
					bestSlot = slotIndex;
				}
			}
		}
		if ( bestBot < 0 ) {
			break;
		}
		taken[bestBot] = qtrue;
		slots[bestSlot].capacity--;
		{
			bot_state_t	*bs = botstates[bots[bestBot]];
			walkerBot_t	*state = &walkerBots[bots[bestBot]];
			int			beacon = slots[bestSlot].beacon;

			if ( state->beacon != beacon && !slots[bestSlot].defend && random() < 0.35f ) {
				BotWalkerChat( bs, va( "Taking beacon %c", WB_Letter( beacon ) ), qfalse );
			}
			state->beacon = beacon;
			state->defend = slots[bestSlot].defend;
			state->assignTime = FloatTime();
			if ( state->defend && WB_FlatDistance( bs->origin, G_Beacon( beacon )->s.origin ) < G_Beacon( beacon )->s.origin2[0] * 2
				&& random() < 0.08f ) {
				BotWalkerChat( bs, va( "Holding %c", WB_Letter( beacon ) ), qfalse );
			}
		}
	}
	// what changed on the beacons: told by a bot of the team that is there or sees it
	for ( index = 0; index < count; index++ ) {
		gentity_t	*beacon = G_Beacon( index );
		qboolean	threat = control[index] >= 0.99f && enemiesNear[index] > 0;
		int			pick, teller = -1;
		float		nearest = 3000;

		for ( pick = 0; pick < numBots; pick++ ) {
			float	distance = Distance( level.clients[bots[pick]].ps.origin, beacon->s.origin );
			if ( distance < nearest ) {
				nearest = distance;
				teller = bots[pick];
			}
		}
		if ( teller >= 0 ) {
			if ( threat && !walkerBeaconThreat[team][index] ) {
				BotWalkerChat( botstates[teller], va( "Enemy at beacon %c", WB_Letter( index ) ), qtrue );
			}
			if ( walkerBeaconOwner[index] == team && beacon->s.modelindex != team ) {
				BotWalkerChat( botstates[teller], va( "We lost %c!", WB_Letter( index ) ), qtrue );
			}
		}
		walkerBeaconThreat[team][index] = threat;
	}
}

/*
=================
the coordinator: the team game - groups and their targets
=================
*/
static void WB_TeamThink( int team ) {
	int		number, members = 0, groupIndex;
	int		list[MAX_CLIENTS];

	for ( number = 0; number < level.maxclients; number++ ) {
		if ( botstates[number] && botstates[number]->inuse && level.clients[number].pers.connected == CON_CONNECTED
			&& level.clients[number].sess.sessionTeam == team ) {
			list[members++] = number;
		}
	}
	for ( groupIndex = 0; groupIndex < MAX_GROUPS; groupIndex++ ) {
		walkerGroups[team][groupIndex].leader = -1;
		walkerGroups[team][groupIndex].members = 0;
		VectorClear( walkerGroups[team][groupIndex].centre );
	}
	for ( number = 0; number < members; number++ ) {
		walkerGroup_t	*group = &walkerGroups[team][number / TEAM_GROUP_SIZE];
		gclient_t		*client = WB_LiveClient( list[number] );

		walkerBots[list[number]].group = number / TEAM_GROUP_SIZE;
		if ( !client ) {
			continue;
		}
		if ( group->leader < 0 ) {
			group->leader = list[number];
		}
		group->members++;
		VectorAdd( group->centre, client->ps.origin, group->centre );
	}
	for ( groupIndex = 0; groupIndex * TEAM_GROUP_SIZE < members; groupIndex++ ) {
		walkerGroup_t	*group = &walkerGroups[team][groupIndex];
		int				enemy, best = -1, previous = group->focus;
		float			bestScore = 0;

		if ( !group->members ) {
			group->focus = -1;
			continue;
		}
		VectorScale( group->centre, 1.0f / group->members, group->centre );
		// the enemy most of the group sees, quickest to destroy, nearest
		for ( enemy = 0; enemy < level.maxclients; enemy++ ) {
			gclient_t	*target = WB_LiveClient( enemy );
			int			seen = 0, member;
			float		score;

			if ( !target || target->sess.sessionTeam == team ) {
				continue;
			}
			for ( member = groupIndex * TEAM_GROUP_SIZE; member < members && member < ( groupIndex + 1 ) * TEAM_GROUP_SIZE; member++ ) {
				bot_state_t	*bs = botstates[list[member]];

				if ( !WB_LiveClient( list[member] ) || Distance( bs->origin, target->ps.origin ) > G_RobotReach( &level.clients[list[member]] ) ) {
					continue;
				}
				if ( BotEntityVisible( bs->entitynum, bs->eye, bs->viewangles, 360, enemy ) > 0 ) {
					seen++;
				}
			}
			if ( !seen ) {
				continue;
			}
			score = seen * 3 - WB_StructureShare( target ) * 2 - Distance( target->ps.origin, group->centre ) / 1500;
			if ( best < 0 || score > bestScore ) {
				bestScore = score;
				best = enemy;
			}
		}
		group->focus = best;
		if ( best >= 0 && best != previous && group->members >= 2 && group->leader >= 0 && random() < 0.4f ) {
			BotWalkerChat( botstates[group->leader], va( "Focus the %s!", bg_robots[G_RobotCurrent( &level.clients[best] )->type].title ), qfalse );
		}
	}
}

/*
=================
BotWalkerFrame

once a server frame from BotAIStartFrame: the coordinator once a second; the messages of
the bots on their kills and retreats
=================
*/
void BotWalkerFrame( void ) {
	int		number, team;

	for ( number = 0; number < MAX_CLIENTS; number++ ) {
		bot_state_t	*bs = botstates[number];
		walkerBot_t	*state;
		gclient_t	*client;

		if ( !bs || !bs->inuse || number >= level.maxclients ) {
			continue;
		}
		client = &level.clients[number];
		state = WB_State( bs );
		if ( client->pers.kills > state->kills ) {
			if ( random() < 0.3f ) {
				static const char *teamLines[] = { "Got one!", "Target down", "One less" };
				static const char *allLines[] = { "Next!", "Who's next?", "Too slow" };
				BotWalkerChat( bs, g_gametype.integer >= GT_TEAM ? teamLines[rand() % 3] : allLines[rand() % 3], qfalse );
			}
			state->kills = client->pers.kills;
		} else if ( client->pers.kills < state->kills ) {
			state->kills = client->pers.kills;
		}
		if ( state->retreatReason != state->retreatSaid && WB_LiveClient( number ) ) {
			if ( g_gametype.integer >= GT_TEAM ) {
				// 03.12.2026: not urgent and every second time - in the first battles of the team
				// game "Need help!" came six times a minute
				if ( state->retreatReason == RETREAT_OUTNUMBERED && random() < 0.5f ) {
					BotWalkerChat( bs, random() < 0.5f ? "Fall back!" : "Need help!", qfalse );
				} else if ( state->retreatReason == RETREAT_STRUCTURE && random() < 0.4f ) {
					BotWalkerChat( bs, "I'm hit, falling back", qfalse );
				}
			}
			state->retreatSaid = state->retreatReason;
		}
	}
	if ( walkerNextThink > FloatTime() ) {
		return;
	}
	walkerNextThink = FloatTime() + 1;
	for ( team = TEAM_RED; team <= TEAM_BLUE; team++ ) {
		if ( !WB_TeamUses( team ) ) {
			continue;
		}
		if ( g_gametype.integer == GT_BEACONS ) {
			WB_BeaconsThink( team );
		} else if ( g_gametype.integer == GT_TEAM ) {
			WB_TeamThink( team );
		}
	}
	// bot_walkerDebug 1: the beacons of the bots once a second
	if ( trap_Cvar_VariableIntegerValue( "bot_walkerDebug" ) && g_gametype.integer == GT_BEACONS ) {
		char	line[512];

		line[0] = 0;
		{
			int		index;

			for ( index = 0; index < G_NumBeacons() && index < 16; index++ ) {
				int		owner = G_Beacon( index )->s.modelindex;
				Q_strcat( line, sizeof( line ), va( "%c%c ", WB_Letter( index ), owner == TEAM_RED ? 'r' : ( owner == TEAM_BLUE ? 'b' : '-' ) ) );
			}
			Q_strcat( line, sizeof( line ), "| " );
		}
		for ( number = 0; number < level.maxclients; number++ ) {
			walkerBot_t	*state = &walkerBots[number];

			if ( !botstates[number] || !botstates[number]->inuse || state->beacon < 0 || !WB_LiveClient( number ) ) {
				continue;
			}
			Q_strcat( line, sizeof( line ), va( "%s%s:%c%s%s ", level.clients[number].sess.sessionTeam == TEAM_RED ? "r" : "b",
				level.clients[number].pers.netname, WB_Letter( state->beacon ), state->defend ? "d" : "",
				trap_Cvar_VariableIntegerValue( "bot_walkerDebug" ) > 1 ? va( "/%d%s", (int)WB_FlatDistance( level.clients[number].ps.origin,
				G_Beacon( state->beacon )->s.origin ), botstates[number]->enemy >= 0 ? "!" : "" ) : "" ) );
		}
		G_Printf( "tactics %d: %s\n", level.time / 1000, line );
	}
	if ( g_gametype.integer == GT_BEACONS ) {
		int		index;

		for ( index = 0; index < G_NumBeacons() && index < 16; index++ ) {
			walkerBeaconOwner[index] = G_Beacon( index )->s.modelindex;
		}
	}
}

/*
=================
BotWalkerReset

a new map: no states of the last one
=================
*/
void BotWalkerReset( void ) {
	int		number, team, group;

	memset( walkerBots, 0, sizeof( walkerBots ) );
	for ( number = 0; number < MAX_CLIENTS; number++ ) {
		walkerBots[number].beacon = -1;
		walkerBots[number].group = -1;
		walkerBots[number].spawnCount = -1;
	}
	for ( team = 0; team < TEAM_NUM_TEAMS; team++ ) {
		walkerTeamChat[team] = 0;
		for ( group = 0; group < MAX_GROUPS; group++ ) {
			walkerGroups[team][group].leader = -1;
			walkerGroups[team][group].focus = -1;
		}
	}
	memset( walkerBeaconOwner, 0, sizeof( walkerBeaconOwner ) );
	memset( walkerOpening, 0, sizeof( walkerOpening ) );
	memset( walkerOpeningSet, 0, sizeof( walkerOpeningSet ) );
	memset( walkerBeaconThreat, 0, sizeof( walkerBeaconThreat ) );
	walkerNextThink = 0;
}

/*
=================
G_BotPickRobot

beacon capture: the robot of the next life of a bot by the need of its team - few
beacons: the scout; no tank alive: the tank; else the fighter; what it has (-1: none
of these left, the caller takes the next)
=================
*/
int G_BotPickRobot( gclient_t *client, int lostMask ) {
	int		want[3], wantCount = 0, index, choice, number, owned = 0, tanks = 0;
	int		team = client->sess.sessionTeam;

	for ( index = 0; index < G_NumBeacons(); index++ ) {
		float	control = G_Beacon( index )->s.angles2[0];
		if ( ( team == TEAM_RED ? -control : control ) >= 0.99f ) {
			owned++;
		}
	}
	for ( number = 0; number < level.maxclients; number++ ) {
		gclient_t	*mate = WB_LiveClient( number );
		if ( mate && mate != client && mate->sess.sessionTeam == team && WB_Role( mate ) == WROLE_TANK ) {
			tanks++;
		}
	}
	if ( owned * 2 <= G_NumBeacons() ) {
		want[wantCount++] = ROBOT_STRIZH;
	}
	if ( !tanks ) {
		want[wantCount++] = ROBOT_MOLOT;
	}
	want[wantCount++] = ROBOT_K7;
	for ( choice = 0; choice < wantCount; choice++ ) {
		for ( index = 0; index < client->pers.numRobots; index++ ) {
			if ( client->pers.robots[index].type == want[choice] && !( lostMask & ( 1 << index ) ) ) {
				return index;
			}
		}
	}
	return -1;
}
