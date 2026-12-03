/*
===========================================================================
WALKER: tactics of the bots (ai_walker.c, BOTS.md).

This file is part of WALKER, based on the Quake III Arena source code
(GPL v2, see COPYING.txt).
===========================================================================
*/

float	BotWalkerAttackDistance( bot_state_t *bs, float fallback );
float	BotWalkerShellSpeed( bot_state_t *bs );
int		BotWalkerFindEnemy( bot_state_t *bs, int curenemy );
float	BotWalkerAggression( bot_state_t *bs );
int		BotWalkerRetreatGoal( bot_state_t *bs, bot_goal_t *goal );
int		BotWalkerFlankSide( bot_state_t *bs, vec3_t sideward );
void	BotWalkerEscapeAbility( bot_state_t *bs );
void	BotWalkerTravelAbility( bot_state_t *bs, bot_goal_t *goal );
int		BotWalkerBeacon( bot_state_t *bs, qboolean *defend );
int		BotWalkerChaseAllowed( bot_state_t *bs );
int		BotWalkerHoldCircle( bot_state_t *bs, vec3_t centre, float *radius );
int		BotWalkerTravelGoal( bot_state_t *bs, bot_goal_t *goal );
int		BotWalkerFollowGoal( bot_state_t *bs, bot_goal_t *goal );
void	BotWalkerChat( bot_state_t *bs, const char *text, qboolean urgent );
void	BotWalkerFrame( void );
void	BotWalkerReset( void );
float	BotWalkerSkill( bot_state_t *bs );
