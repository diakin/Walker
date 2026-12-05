/*
===========================================================================
Copyright (C) 1999-2005 Id Software, Inc.

This file is part of Quake III Arena source code.

Quake III Arena source code is free software; you can redistribute it
and/or modify it under the terms of the GNU General Public License as
published by the Free Software Foundation; either version 2 of the License,
or (at your option) any later version.

Quake III Arena source code is distributed in the hope that it will be
useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
GNU General Public License for more details.

You should have received a copy of the GNU General Public License
along with Foobar; if not, write to the Free Software
Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA  02110-1301  USA
===========================================================================
*/
// tr_sunshadow.c -- WALKER: sun shadows of the buildings and props

/*

The map generator writes the convex shapes of the buildings and props to
maps/<map>.casters (walker/tools/make_props.py, write_casters); q3map does not
let them block the sun (q3map_nosunshadow), so their sun shadows are drawn
here as stencil shadow volumes, into the same stencil buffer as the robot
shadows, and RB_ShadowFinish darkens all of them at once.

Each volume is the caster swept away from the sun: the near cap is the side
of the caster that faces away from the sun (moved a little further, so the
caster does not shadow itself), the far cap is the same side moved to where
the sweep leaves the world bounds, and the sides are the silhouette edges
swept. The volumes are counted with the depth-fail method, which stays right
when the camera is inside a shadow. They are rebuilt only when the sun
direction or r_sunShadows changes; every frame the volumes outside the view
frustum are skipped.

A surface that faces away from the sun gets no direct sunlight in the baked
lighting already; a volume over it would darken it a second time. After the
volumes are counted, the visible world triangles that face away from the sun
are drawn again (depth equal) and clear the stencil where they are in front.

r_sunShadows: 0 off, 1 simple (fewer, coarser shapes), 2 full.

WALKER 05.12.2026: a map may have a second, weaker sun (worldspawn "sun2"
"dx dy dz r g b", wk_spires). Its volumes are a second set, drawn after the
first shadows are darkened: the stencil is cleared, the second volumes are
counted, the triangles facing away from the second sun clear it again, and
the shadow multiplies by the colour of the key (a weak violet shadow).

*/

#include "tr_local.h"

#define	CASTER_BOTH		0
#define	CASTER_SIMPLE	1
#define	CASTER_FULL		2

#define	SELF_SHADOW_GAP	1.0f

#ifndef GL_INCR_WRAP_EXT
#define	GL_INCR_WRAP_EXT	0x8507
#define	GL_DECR_WRAP_EXT	0x8508
#endif		// the near cap is moved this far from the caster

typedef struct {
	int		level;
	int		firstVert, numVerts;
	int		firstTri, numTris;
	// the volumes for each sun, filled by R_BuildSunVolumes
	int		firstVolumeIndex[2], numVolumeIndexes[2];
	vec3_t	volumeBounds[2][2];
} sunCaster_t;

static int			numCasters;
static sunCaster_t	*casters;
static vec3_t		*casterVerts;
static int			(*casterTris)[3];
static int			(*casterNeighbours)[3];	// triangle across each edge, -1 if none
static vec3_t		*casterNormals;

static int			maxVolumeVerts;
static vec3_t		*volumeVerts;
static glIndex_t	*volumeIndexes;
static glIndex_t	*frameIndexes;

static int			maxAwayVerts;
static vec3_t		*awayVerts;			// world triangles facing away from the sun, this view

static vec3_t		builtSunDirection[2];

// WALKER: the volumes in video memory (tr_vbo.c); the visible casters as ranges of it
static unsigned int	volumeBuffer[2];
static GLint		*volumeFirsts;
static GLsizei		*volumeCounts;
// the away-facing world triangles of this view as ranges of the map's second index buffer
#define	MAX_AWAY_RANGES	8192
static GLsizei		awayRangeCounts[MAX_AWAY_RANGES];
static const void	*awayRangeOffsets[MAX_AWAY_RANGES];
static int			numAwayRanges;
// those of surfaces with deformVertexes lodshift, drawn with the vertex program; the
// program depends on the depth of the move and the level only, so the ranges with the
// same two go in one call (RB_DrawShiftRanges)
#define	MAX_SHIFT_RANGES	1024
static GLsizei		shiftRangeCounts[MAX_SHIFT_RANGES];
static const void	*shiftRangeOffsets[MAX_SHIFT_RANGES];
static const deformStage_t	*shiftRangeDeforms[MAX_SHIFT_RANGES];
static float		shiftRangeDepths[MAX_SHIFT_RANGES];
static int			numShiftRanges;
static GLsizei		groupRangeCounts[MAX_SHIFT_RANGES];
static const void	*groupRangeOffsets[MAX_SHIFT_RANGES];
static qboolean		shiftRangeDrawn[MAX_SHIFT_RANGES];
static int			builtLevel[2] = { -1, -1 };
static qboolean		stencilWrap;

/*
===============
R_FindNeighbours
===============
*/
static void R_FindNeighbours( sunCaster_t *caster ) {
	int		tri, other, edge, otherEdge;
	int		*corners, *otherCorners;

	for ( tri = 0 ; tri < caster->numTris ; tri++ ) {
		corners = casterTris[caster->firstTri + tri];
		for ( edge = 0 ; edge < 3 ; edge++ ) {
			casterNeighbours[caster->firstTri + tri][edge] = -1;
			for ( other = 0 ; other < caster->numTris ; other++ ) {
				if ( other == tri ) {
					continue;
				}
				otherCorners = casterTris[caster->firstTri + other];
				for ( otherEdge = 0 ; otherEdge < 3 ; otherEdge++ ) {
					// a shared edge runs the other way in the neighbour
					if ( otherCorners[otherEdge] == corners[( edge + 1 ) % 3]
						&& otherCorners[( otherEdge + 1 ) % 3] == corners[edge] ) {
						casterNeighbours[caster->firstTri + tri][edge] = other;
					}
				}
			}
		}
	}
}

/*
===============
R_LoadSunCasters

Called after the world is loaded; the data lives on the level hunk.
===============
*/
void R_LoadSunCasters( const char *bspName ) {
	char		name[MAX_QPATH];
	char		*buffer, *cursor, *token;
	int			pass, count, verts, tris, index, corner, axis;
	int			totalVerts, totalTris, totalVolumeVerts;
	sunCaster_t	*caster;
	float		*a, *b, *c;
	vec3_t		edge1, edge2;

	numCasters = 0;
	builtLevel[0] = builtLevel[1] = -1;
	COM_StripExtension( bspName, name );
	Q_strcat( name, sizeof( name ), ".casters" );
	if ( ri.FS_ReadFile( name, (void **)&buffer ) <= 0 ) {
		return;
	}

	stencilWrap = strstr( glConfig.extensions_string, "GL_EXT_stencil_wrap" ) != NULL;

	// first pass counts, second pass fills
	totalVerts = totalTris = count = 0;
	for ( pass = 0 ; pass < 2 ; pass++ ) {
		cursor = buffer;
		count = totalVerts = totalTris = 0;
		while ( 1 ) {
			token = COM_Parse( &cursor );
			if ( !token[0] ) {
				break;
			}
			caster = pass ? &casters[count] : NULL;
			if ( caster ) {
				caster->level = atoi( token );
			}
			verts = atoi( COM_Parse( &cursor ) );
			tris = atoi( COM_Parse( &cursor ) );
			if ( verts < 4 || tris < 4 ) {
				ri.Printf( PRINT_WARNING, "WARNING: bad caster in %s\n", name );
				ri.FS_FreeFile( buffer );
				numCasters = 0;
				return;
			}
			if ( caster ) {
				caster->firstVert = totalVerts;
				caster->numVerts = verts;
				caster->firstTri = totalTris;
				caster->numTris = tris;
			}
			for ( index = 0 ; index < verts ; index++ ) {
				for ( axis = 0 ; axis < 3 ; axis++ ) {
					token = COM_Parse( &cursor );
					if ( caster ) {
						casterVerts[totalVerts + index][axis] = atof( token );
					}
				}
			}
			for ( index = 0 ; index < tris ; index++ ) {
				for ( corner = 0 ; corner < 3 ; corner++ ) {
					token = COM_Parse( &cursor );
					if ( caster ) {
						casterTris[totalTris + index][corner] = atoi( token );
					}
				}
			}
			totalVerts += verts;
			totalTris += tris;
			count++;
		}
		if ( !pass ) {
			casters = ri.Hunk_Alloc( count * sizeof( *casters ), h_low );
			casterVerts = ri.Hunk_Alloc( totalVerts * sizeof( *casterVerts ), h_low );
			casterTris = ri.Hunk_Alloc( totalTris * sizeof( *casterTris ), h_low );
			casterNeighbours = ri.Hunk_Alloc( totalTris * sizeof( *casterNeighbours ), h_low );
			casterNormals = ri.Hunk_Alloc( totalTris * sizeof( *casterNormals ), h_low );
		}
	}
	ri.FS_FreeFile( buffer );
	numCasters = count;

	// triangle normals, neighbours; worst case volume: both caps and every edge
	totalVolumeVerts = 0;
	for ( index = 0 ; index < numCasters ; index++ ) {
		caster = &casters[index];
		for ( tris = 0 ; tris < caster->numTris ; tris++ ) {
			a = casterVerts[caster->firstVert + casterTris[caster->firstTri + tris][0]];
			b = casterVerts[caster->firstVert + casterTris[caster->firstTri + tris][1]];
			c = casterVerts[caster->firstVert + casterTris[caster->firstTri + tris][2]];
			VectorSubtract( b, a, edge1 );
			VectorSubtract( c, a, edge2 );
			CrossProduct( edge1, edge2, casterNormals[caster->firstTri + tris] );
			VectorNormalize( casterNormals[caster->firstTri + tris] );
		}
		R_FindNeighbours( caster );
		totalVolumeVerts += caster->numTris * 3 * 2 + caster->numTris * 3 * 6;
	}
	maxVolumeVerts = totalVolumeVerts;
	volumeVerts = ri.Hunk_Alloc( maxVolumeVerts * sizeof( *volumeVerts ), h_low );
	volumeIndexes = ri.Hunk_Alloc( maxVolumeVerts * sizeof( *volumeIndexes ), h_low );
	frameIndexes = ri.Hunk_Alloc( maxVolumeVerts * sizeof( *frameIndexes ), h_low );
	volumeFirsts = ri.Hunk_Alloc( ( numCasters + 1 ) * sizeof( *volumeFirsts ), h_low );
	volumeCounts = ri.Hunk_Alloc( ( numCasters + 1 ) * sizeof( *volumeCounts ), h_low );

	// room for every world triangle (faces and models)
	maxAwayVerts = 0;
	for ( index = 0 ; index < tr.world->numsurfaces ; index++ ) {
		surfaceType_t	*surface = tr.world->surfaces[index].data;
		if ( *surface == SF_FACE ) {
			maxAwayVerts += ( (srfSurfaceFace_t *)surface )->numIndices;
		} else if ( *surface == SF_TRIANGLES ) {
			maxAwayVerts += ( (srfTriangles_t *)surface )->numIndexes;
		}
	}
	awayVerts = ri.Hunk_Alloc( ( maxAwayVerts + 1 ) * sizeof( *awayVerts ), h_low );

	ri.Printf( PRINT_ALL, "%i sun shadow casters, %i triangles\n", numCasters, totalTris );
}

/*
===============
R_SunDirection, R_SecondSunActive
===============
*/
const float *R_SunDirection( int sun ) {
	return sun && tr.world ? tr.world->sun2Direction : tr.sunDirection;
}

qboolean R_SecondSunActive( void ) {
	return tr.world && VectorLength( tr.world->sun2Shadow ) > 0 && VectorLength( tr.world->sun2Direction ) > 0.5f;
}

/*
===============
R_SweepLength

How far the caster can be swept along the direction before a vertex leaves
the world bounds (the far cap must stay inside the far clip plane).
===============
*/
static float R_SweepLength( sunCaster_t *caster, const vec3_t sweep ) {
	vec3_t	*bounds = tr.world->bmodels[0].bounds;
	float	length, limit;
	int		index, axis;
	float	*point;

	length = 1e9f;
	for ( index = 0 ; index < caster->numVerts ; index++ ) {
		point = casterVerts[caster->firstVert + index];
		for ( axis = 0 ; axis < 3 ; axis++ ) {
			if ( sweep[axis] > 0.0001f ) {
				limit = ( bounds[1][axis] - 2 - point[axis] ) / sweep[axis];
			} else if ( sweep[axis] < -0.0001f ) {
				limit = ( bounds[0][axis] + 2 - point[axis] ) / sweep[axis];
			} else {
				continue;
			}
			if ( limit < length ) {
				length = limit;
			}
		}
	}
	return length;
}

/*
===============
R_BuildSunVolumes
===============
*/
static void R_BuildSunVolumes( int level, int sun ) {
	int			index, tri, edge, corner, numVerts;
	sunCaster_t	*caster;
	vec3_t		sweep, nearOffset, farOffset;
	float		length, *a, *b;
	int			*corners;
	vec3_t		quad[4];

	const float	*sunDirection = R_SunDirection( sun );

	VectorCopy( sunDirection, builtSunDirection[sun] );
	builtLevel[sun] = level;
	VectorScale( sunDirection, -1, sweep );
	VectorScale( sweep, SELF_SHADOW_GAP, nearOffset );

	numVerts = 0;
	for ( index = 0 ; index < numCasters ; index++ ) {
		caster = &casters[index];
		caster->numVolumeIndexes[sun] = 0;
		if ( caster->level == ( level == 1 ? CASTER_FULL : CASTER_SIMPLE ) ) {
			continue;
		}
		length = R_SweepLength( caster, sweep );
		if ( length < 4 ) {
			continue;
		}
		VectorScale( sweep, length, farOffset );
		caster->firstVolumeIndex[sun] = numVerts;
		ClearBounds( caster->volumeBounds[sun][0], caster->volumeBounds[sun][1] );

#define	EMIT( point ) \
		VectorCopy( point, volumeVerts[numVerts] ); \
		AddPointToBounds( point, caster->volumeBounds[sun][0], caster->volumeBounds[sun][1] ); \
		volumeIndexes[numVerts] = numVerts; \
		numVerts++;

		for ( tri = 0 ; tri < caster->numTris ; tri++ ) {
			if ( DotProduct( casterNormals[caster->firstTri + tri], sunDirection ) > 0 ) {
				continue;		// lit side
			}
			corners = casterTris[caster->firstTri + tri];

			// near cap, facing into the caster: reversed winding
			for ( corner = 2 ; corner >= 0 ; corner-- ) {
				VectorAdd( casterVerts[caster->firstVert + corners[corner]], nearOffset, quad[0] );
				EMIT( quad[0] );
			}
			// far cap
			for ( corner = 0 ; corner < 3 ; corner++ ) {
				VectorAdd( casterVerts[caster->firstVert + corners[corner]], farOffset, quad[0] );
				EMIT( quad[0] );
			}
			// sides on the silhouette edges (the neighbour faces the sun)
			for ( edge = 0 ; edge < 3 ; edge++ ) {
				int neighbour = casterNeighbours[caster->firstTri + tri][edge];
				if ( neighbour >= 0
					&& DotProduct( casterNormals[caster->firstTri + neighbour], sunDirection ) <= 0 ) {
					continue;
				}
				a = casterVerts[caster->firstVert + corners[edge]];
				b = casterVerts[caster->firstVert + corners[( edge + 1 ) % 3]];
				VectorAdd( a, nearOffset, quad[0] );
				VectorAdd( b, nearOffset, quad[1] );
				VectorAdd( b, farOffset, quad[2] );
				VectorAdd( a, farOffset, quad[3] );
				EMIT( quad[0] );
				EMIT( quad[1] );
				EMIT( quad[2] );
				EMIT( quad[0] );
				EMIT( quad[2] );
				EMIT( quad[3] );
			}
		}
#undef EMIT
		caster->numVolumeIndexes[sun] = numVerts - caster->firstVolumeIndex[sun];
	}
	if ( numVerts > maxVolumeVerts ) {
		ri.Error( ERR_DROP, "R_BuildSunVolumes: overflow" );
	}

	// WALKER: into video memory; every frame only the ranges of the visible casters
	R_VBODeleteBuffer( &volumeBuffer[sun] );
	volumeBuffer[sun] = R_VBOCreateBuffer( qfalse, numVerts * sizeof( vec3_t ), volumeVerts );
}

/*
===============
R_SunShadowShutdownGL

before OpenGL goes: the buffer goes with it, the volumes are built again
===============
*/
void R_SunShadowShutdownGL( void ) {
	R_VBODeleteBuffer( &volumeBuffer[0] );
	R_VBODeleteBuffer( &volumeBuffer[1] );
	builtLevel[0] = builtLevel[1] = -1;
}

/*
===============
R_SunShadowsActive
===============
*/
qboolean R_SunShadowsActive( void ) {
	return numCasters > 0 && r_sunShadows->integer > 0 && glConfig.stencilBits >= 4
		&& VectorLength( tr.sunLight ) > 0;
}

/*
===============
RB_SunShadowVolumes

Draws the visible volumes into the stencil buffer; returns qtrue if any.
===============
*/
/*
===============
RB_CollectAwayTriangles

The opaque world triangles of this view that face away from the sun.
===============
*/
static int RB_CollectAwayTriangles( drawSurf_t *drawSurfs, int numDrawSurfs, int sun ) {
	int				index, tri, corner, entityNum, fogNum, dlighted, numVerts;
	shader_t		*shader;
	surfaceType_t	*surface;
	srfSurfaceFace_t	*face;
	srfTriangles_t	*triangles;
	int				*indexes;
	float			*a, *b, *c;
	vec3_t			edge1, edge2, normal;
	qboolean		useBuffers = R_VBOWorldAwayActive( sun );
	const float		*sunDirection = R_SunDirection( sun );

	numVerts = 0;
	numAwayRanges = 0;
	numShiftRanges = 0;
	for ( index = 0 ; index < numDrawSurfs ; index++ ) {
		R_DecomposeSort( drawSurfs[index].sort, &entityNum, &shader, &fogNum, &dlighted );
		if ( entityNum != ENTITYNUM_WORLD || shader->sort > SS_OPAQUE ) {
			continue;
		}
		surface = drawSurfs[index].surface;

		// WALKER: in the map's buffers: the range of its away triangles (tr_vbo.c); models
		// in two detail levels only outside the band, where lodshift moves nothing
		if ( useBuffers ) {
			int			first = -1, count = 0;

			// lodshift surfaces moved by the program when drawn: the same program here,
			// or the depth test of this pass misses them
			if ( *surface == SF_TRIANGLES && ( (srfTriangles_t *)surface )->vboNumIndexes && shader->numDeforms == 1
				&& shader->deforms[0].deformation == DEFORM_LODSHIFT && GLSL_LodShiftAvailable() ) {
				srfTriangles_t	*tri = (srfTriangles_t *)surface;
				if ( tri->vboAwayCount[sun] && numShiftRanges < MAX_SHIFT_RANGES ) {
					shiftRangeOffsets[numShiftRanges] = (const void *)( (size_t)tri->vboAwayFirst[sun] * sizeof( glIndex_t ) );
					shiftRangeCounts[numShiftRanges] = tri->vboAwayCount[sun];
					shiftRangeDeforms[numShiftRanges] = &shader->deforms[0];
					shiftRangeDepths[numShiftRanges] = R_LodShiftDepth( &shader->deforms[0] );
					numShiftRanges++;
				}
				continue;
			}
			if ( *surface == SF_FACE && ( (srfSurfaceFace_t *)surface )->vboNumIndexes ) {
				first = ( (srfSurfaceFace_t *)surface )->vboAwayFirst[sun];
				count = ( (srfSurfaceFace_t *)surface )->vboAwayCount[sun];
			} else if ( *surface == SF_TRIANGLES && ( (srfTriangles_t *)surface )->vboNumIndexes
				&& !( shader->numDeforms && ( shader->deforms[0].deformation != DEFORM_LODSHIFT
					|| !R_LodShiftStill( &shader->deforms[0], ( (srfTriangles_t *)surface )->bounds ) ) ) ) {
				first = ( (srfTriangles_t *)surface )->vboAwayFirst[sun];
				count = ( (srfTriangles_t *)surface )->vboAwayCount[sun];
			}
			if ( first >= 0 ) {
				const void	*offset = (const void *)( (size_t)first * sizeof( glIndex_t ) );
				if ( !count ) {
					continue;
				}
				if ( numAwayRanges && (const byte *)awayRangeOffsets[numAwayRanges - 1]
					+ awayRangeCounts[numAwayRanges - 1] * sizeof( glIndex_t ) == (const byte *)offset ) {
					awayRangeCounts[numAwayRanges - 1] += count;
					continue;
				}
				if ( numAwayRanges < MAX_AWAY_RANGES ) {
					awayRangeOffsets[numAwayRanges] = offset;
					awayRangeCounts[numAwayRanges] = count;
					numAwayRanges++;
					continue;
				}
			}
		}

		if ( *surface == SF_FACE ) {
			face = (srfSurfaceFace_t *)surface;
			if ( DotProduct( face->plane.normal, sunDirection ) > 0
				|| numVerts + face->numIndices > maxAwayVerts ) {
				continue;
			}
			indexes = (int *)( (byte *)face + face->ofsIndices );
			for ( corner = 0 ; corner < face->numIndices ; corner++ ) {
				VectorCopy( face->points[indexes[corner]], awayVerts[numVerts] );
				numVerts++;
			}
		} else if ( *surface == SF_TRIANGLES ) {
			triangles = (srfTriangles_t *)surface;
			// the away-facing triangles are found once and kept until the sun moves
			if ( !triangles->awayIndexes[sun] || !VectorCompare( triangles->awaySunDirection[sun], sunDirection ) ) {
				if ( !triangles->awayIndexes[sun] ) {
					triangles->awayIndexes[sun] = ri.Hunk_Alloc( triangles->numIndexes * sizeof( int ), h_low );
				}
				triangles->numAwayIndexes[sun] = 0;
				for ( tri = 0 ; tri < triangles->numIndexes ; tri += 3 ) {
					a = triangles->verts[triangles->indexes[tri]].xyz;
					b = triangles->verts[triangles->indexes[tri + 1]].xyz;
					c = triangles->verts[triangles->indexes[tri + 2]].xyz;
					VectorSubtract( b, a, edge1 );
					VectorSubtract( c, a, edge2 );
					CrossProduct( edge1, edge2, normal );
					// Quake winding is clockwise: this normal points into the model
					if ( DotProduct( normal, sunDirection ) < 0 ) {
						continue;
					}
					triangles->awayIndexes[sun][triangles->numAwayIndexes[sun]++] = triangles->indexes[tri];
					triangles->awayIndexes[sun][triangles->numAwayIndexes[sun]++] = triangles->indexes[tri + 1];
					triangles->awayIndexes[sun][triangles->numAwayIndexes[sun]++] = triangles->indexes[tri + 2];
				}
				VectorCopy( sunDirection, triangles->awaySunDirection[sun] );
			}
			if ( numVerts + triangles->numAwayIndexes[sun] > maxAwayVerts ) {
				continue;
			}
			// models in two detail levels are drawn moved (deformVertexes lodshift): the
			// same move here, or the depth test of this pass misses them
			if ( shader->numDeforms && shader->deforms[0].deformation == DEFORM_LODSHIFT ) {
				for ( tri = 0 ; tri < triangles->numAwayIndexes[sun] ; tri++ ) {
					R_LodShiftPoint( &shader->deforms[0], backEnd.viewParms.or.origin,
						triangles->verts[triangles->awayIndexes[sun][tri]].xyz, awayVerts[numVerts] );
					numVerts++;
				}
				continue;
			}
			for ( tri = 0 ; tri < triangles->numAwayIndexes[sun] ; tri++ ) {
				VectorCopy( triangles->verts[triangles->awayIndexes[sun][tri]].xyz, awayVerts[numVerts] );
				numVerts++;
			}
		}
	}
	return numVerts;
}

/*
===============
RB_DrawShiftRanges

The ranges of the lodshift surfaces, a call for each depth of the move and level
(with r_simpleModels 0 nothing moves: one call for all); the map's buffers bound.
===============
*/
static void RB_DrawShiftRanges( void ) {
	int			first, other, groupCount;
	float		depth;
	qboolean	farLevel;

	Com_Memset( shiftRangeDrawn, 0, numShiftRanges * sizeof( shiftRangeDrawn[0] ) );
	for ( first = 0 ; first < numShiftRanges ; first++ ) {
		if ( shiftRangeDrawn[first] ) {
			continue;
		}
		depth = shiftRangeDepths[first];
		farLevel = shiftRangeDeforms[first]->moveVector[0] != 0;
		groupCount = 0;
		for ( other = first ; other < numShiftRanges ; other++ ) {
			if ( shiftRangeDrawn[other] || shiftRangeDepths[other] != depth
				|| ( depth != 0 && ( shiftRangeDeforms[other]->moveVector[0] != 0 ) != farLevel ) ) {
				continue;		// with no move the level does not matter
			}
			shiftRangeDrawn[other] = qtrue;
			// joined to the previous range when it goes on in the buffer
			if ( groupCount && (const byte *)groupRangeOffsets[groupCount - 1]
				+ groupRangeCounts[groupCount - 1] * sizeof( glIndex_t ) == (const byte *)shiftRangeOffsets[other] ) {
				groupRangeCounts[groupCount - 1] += shiftRangeCounts[other];
				continue;
			}
			groupRangeOffsets[groupCount] = shiftRangeOffsets[other];
			groupRangeCounts[groupCount] = shiftRangeCounts[other];
			groupCount++;
		}
		GLSL_LodShiftBegin( shiftRangeDeforms[first] );
		R_VBODrawRanges( groupCount, groupRangeCounts, groupRangeOffsets );
	}
}

qboolean RB_SunShadowVolumes( drawSurf_t *drawSurfs, int numDrawSurfs, int sun ) {
	int			index, level, count, numIndexes, numAway, numRanges;
	sunCaster_t	*caster;
	int			plane;

	if ( !R_SunShadowsActive() || backEnd.viewParms.isPortal
		|| ( backEnd.refdef.rdflags & RDF_NOWORLDMODEL ) ) {
		return qfalse;
	}
	// the second sun only with its volumes in video memory (the first set keeps the
	// processor's copy for the old way)
	if ( sun && ( !R_SecondSunActive() || !volumeBuffer[0] ) ) {
		return qfalse;
	}
	level = r_sunShadows->integer >= 2 ? 2 : 1;
	if ( level != builtLevel[sun] || !VectorCompare( builtSunDirection[sun], R_SunDirection( sun ) ) ) {
		R_BuildSunVolumes( level, sun );
	}
	if ( sun && !volumeBuffer[1] ) {
		return qfalse;
	}

	// volumes inside the view frustum
	numIndexes = 0;
	numRanges = 0;
	for ( index = 0 ; index < numCasters ; index++ ) {
		caster = &casters[index];
		if ( !caster->numVolumeIndexes[sun] ) {
			continue;
		}
		for ( plane = 0 ; plane < 4 ; plane++ ) {
			if ( BoxOnPlaneSide( caster->volumeBounds[sun][0], caster->volumeBounds[sun][1],
				&backEnd.viewParms.frustum[plane] ) == 2 ) {
				break;		// entirely behind this frustum plane
			}
		}
		if ( plane < 4 ) {
			continue;
		}
		count = caster->numVolumeIndexes[sun];
		if ( volumeBuffer[sun] ) {
			// WALKER: a range of the buffer, joined to the previous one when it goes on
			if ( numRanges && volumeFirsts[numRanges - 1] + volumeCounts[numRanges - 1] == caster->firstVolumeIndex[sun] ) {
				volumeCounts[numRanges - 1] += count;
			} else {
				volumeFirsts[numRanges] = caster->firstVolumeIndex[sun];
				volumeCounts[numRanges] = count;
				numRanges++;
			}
			numIndexes += count;
			continue;
		}
		Com_Memcpy( frameIndexes + numIndexes, volumeIndexes + caster->firstVolumeIndex[sun], count * sizeof( glIndex_t ) );
		numIndexes += count;
	}
	if ( !numIndexes ) {
		return qfalse;
	}

	qglLoadMatrixf( backEnd.viewParms.world.modelMatrix );
	GL_Bind( tr.whiteImage );
	GL_State( GLS_SRCBLEND_ONE | GLS_DSTBLEND_ZERO );		// depth test, no depth write
	qglColorMask( GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE );
	qglDisable( GL_FOG );
	qglEnable( GL_STENCIL_TEST );
	qglStencilFunc( GL_ALWAYS, 0, 255 );
	qglEnable( GL_CULL_FACE );

	// only the vertex array may stay on: the arrays of the last shader are much shorter
	// than the volumes, and the driver would read far past their end. The original
	// DrawMultitextured leaves the texture coordinate array of the second unit on.
	if ( qglActiveTextureARB ) {
		GL_SelectTexture( 1 );
		qglDisableClientState( GL_TEXTURE_COORD_ARRAY );
		qglDisable( GL_TEXTURE_2D );
		GL_SelectTexture( 0 );
	}
	qglDisableClientState( GL_TEXTURE_COORD_ARRAY );
	qglDisableClientState( GL_COLOR_ARRAY );

	// depth fail: the back faces behind the scene count up, then the front faces
	// behind it count down (all increments first: no underflow without wrapping)
	if ( volumeBuffer[sun] ) {
		R_VBOBindBuffers( volumeBuffer[sun], 0 );
		qglVertexPointer( 3, GL_FLOAT, 0, NULL );
		qglCullFace( GL_FRONT );
		qglStencilOp( GL_KEEP, stencilWrap ? GL_INCR_WRAP_EXT : GL_INCR, GL_KEEP );
		R_VBODrawArrayRanges( numRanges, volumeFirsts, volumeCounts );
		qglCullFace( GL_BACK );
		qglStencilOp( GL_KEEP, stencilWrap ? GL_DECR_WRAP_EXT : GL_DECR, GL_KEEP );
		R_VBODrawArrayRanges( numRanges, volumeFirsts, volumeCounts );
		R_VBOBindBuffers( 0, 0 );
	} else {
		qglVertexPointer( 3, GL_FLOAT, 0, volumeVerts );
		qglCullFace( GL_FRONT );
		qglStencilOp( GL_KEEP, stencilWrap ? GL_INCR_WRAP_EXT : GL_INCR, GL_KEEP );
		qglDrawElements( GL_TRIANGLES, numIndexes, GL_INDEX_TYPE, frameIndexes );
		backEnd.pc.c_drawCalls += 2;
		qglCullFace( GL_BACK );
		qglStencilOp( GL_KEEP, stencilWrap ? GL_DECR_WRAP_EXT : GL_DECR, GL_KEEP );
		qglDrawElements( GL_TRIANGLES, numIndexes, GL_INDEX_TYPE, frameIndexes );
	}

	// no shadow on what faces away from the sun (it has no direct sunlight anyway)
	numAway = RB_CollectAwayTriangles( drawSurfs, numDrawSurfs, sun );
	if ( numAway || numAwayRanges || numShiftRanges ) {
		GL_State( GLS_SRCBLEND_ONE | GLS_DSTBLEND_ZERO | GLS_DEPTHFUNC_EQUAL );
		qglColorMask( GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE );
		qglDisable( GL_CULL_FACE );
		qglStencilOp( GL_KEEP, GL_KEEP, GL_ZERO );
	}
	if ( numAwayRanges ) {
		// WALKER: from the map's buffers (the same vertexes as drawn: depth equal holds)
		R_VBOBindWorldAway( sun );
		qglVertexPointer( 3, GL_FLOAT, sizeof( vboVertex_t ), NULL );
		R_VBODrawRanges( numAwayRanges, awayRangeCounts, awayRangeOffsets );
		R_VBOBindBuffers( 0, 0 );
	}
	if ( numShiftRanges ) {
		R_VBOBindWorldAway( sun );
		qglVertexPointer( 3, GL_FLOAT, sizeof( vboVertex_t ), NULL );
		RB_DrawShiftRanges();
		GLSL_LodShiftEnd();
		R_VBOBindBuffers( 0, 0 );
	}
	if ( numAway ) {
		qglVertexPointer( 3, GL_FLOAT, 0, awayVerts );
		qglDrawArrays( GL_TRIANGLES, 0, numAway );
		backEnd.pc.c_drawCalls++;
	}
	qglVertexPointer( 3, GL_FLOAT, 16, tess.xyz );	// not left in a buffer

	qglEnableClientState( GL_TEXTURE_COORD_ARRAY );
	qglColorMask( GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE );
	qglDisable( GL_STENCIL_TEST );
	glState.faceCulling = -1;		// the next GL_Cull sets the culling again
	return qtrue;
}


/*
===============
RB_ClearShadowReceivers

WALKER: the surfaces whose shader says receiveNoShadows (the statues of wk_site)
are drawn once more without color, a little toward the camera, and clear the
stencil where they are in front: no shadow volume darkens them. Their own sun
volumes are convex shapes of slices of the model, close to it but not exact;
on the bronze they gave angular dark patches (02.12.2026). The models get
their shading from the light grid (rgbGen lightingDiffuse) anyway.
===============
*/
void RB_ClearShadowReceivers( drawSurf_t *drawSurfs, int numDrawSurfs, qboolean sunShadows ) {
	int			index, entityNum, fogNum, dlighted, drawnEntity = -1;
	shader_t	*shader;
	qboolean	started = qfalse;

	if ( glConfig.stencilBits < 4 || ( r_shadows->integer != 2 && !sunShadows )
		|| ( backEnd.refdef.rdflags & RDF_STUDIOLIGHT ) ) {
		return;
	}
	for ( index = 0 ; index < numDrawSurfs ; index++ ) {
		R_DecomposeSort( drawSurfs[index].sort, &entityNum, &shader, &fogNum, &dlighted );
		if ( !shader->receiveNoShadows ) {
			continue;
		}
		if ( !started ) {
			R_VBOBindBuffers( 0, 0 );
			if ( qglActiveTextureARB ) {
				GL_SelectTexture( 1 );
				qglDisableClientState( GL_TEXTURE_COORD_ARRAY );
				qglDisable( GL_TEXTURE_2D );
				GL_SelectTexture( 0 );
			}
			qglDisableClientState( GL_TEXTURE_COORD_ARRAY );
			qglDisableClientState( GL_COLOR_ARRAY );
			GL_Bind( tr.whiteImage );
			GL_State( GLS_SRCBLEND_ONE | GLS_DSTBLEND_ZERO );		// depth test, no depth write
			qglColorMask( GL_FALSE, GL_FALSE, GL_FALSE, GL_FALSE );
			qglDisable( GL_CULL_FACE );
			qglEnable( GL_STENCIL_TEST );
			qglStencilFunc( GL_ALWAYS, 0, 255 );
			qglStencilOp( GL_KEEP, GL_KEEP, GL_ZERO );
			// the surface was drawn by the material program from video memory: here the same
			// vertexes from the tess buffer, moved a little toward the camera for the depth test
			qglEnable( GL_POLYGON_OFFSET_FILL );
			qglPolygonOffset( -1, -4 );
			started = qtrue;
		}
		if ( entityNum != drawnEntity ) {
			if ( entityNum == ENTITYNUM_WORLD ) {
				backEnd.currentEntity = &tr.worldEntity;
				backEnd.or = backEnd.viewParms.world;
			} else {
				backEnd.currentEntity = &backEnd.refdef.entities[entityNum];
				R_RotateForEntity( backEnd.currentEntity, &backEnd.viewParms, &backEnd.or );
			}
			qglLoadMatrixf( backEnd.or.modelMatrix );
			drawnEntity = entityNum;
		}
		tess.numIndexes = 0;
		tess.numVertexes = 0;
		tess.numVboRanges = 0;
		tess.shader = shader;
		tess.meshAllowed = qfalse;
		tess.meshModel = NULL;
		tess.vboAllowed = 0;
		rb_surfaceTable[ *drawSurfs[index].surface ]( drawSurfs[index].surface );
		if ( tess.numIndexes ) {
			qglVertexPointer( 3, GL_FLOAT, 16, tess.xyz );
			qglDrawElements( GL_TRIANGLES, tess.numIndexes, GL_INDEX_TYPE, tess.indexes );
			backEnd.pc.c_drawCalls++;
		}
		tess.numIndexes = 0;
		tess.numVertexes = 0;
	}
	if ( !started ) {
		return;
	}
	qglDisable( GL_POLYGON_OFFSET_FILL );
	qglColorMask( GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE );
	qglDisable( GL_STENCIL_TEST );
	backEnd.currentEntity = &tr.worldEntity;
	backEnd.or = backEnd.viewParms.world;
	qglLoadMatrixf( backEnd.viewParms.world.modelMatrix );
}
