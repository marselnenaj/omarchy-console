#!/usr/bin/env python3
# Builds shaders/SMAA.glsl from an upstream checkout: python3 tools/make_smaa.py <iryoku/smaa checkout> shaders/SMAA.glsl
# (upstream commit 71c806a838bdd7d517df19192a20f0c61b3ca29d, MIT).
"""Build shaders/SMAA.glsl and SMAA_ULTRA.glsl for mpv (gpu-next) from the upstream SMAA sources.

  make_smaa.py UPSTREAM_DIR OUT_DIR

UPSTREAM_DIR holds SMAA.hlsl, AreaTex.h and SearchTex.h of https://github.com/iryoku/smaa at the
commit named in COMMIT below. The blending weight pass is taken from SMAA.hlsl unchanged (its own
GLSL mode); the edge and the blending pass are written for mpv's luma plane.
"""
import re, sys, os

COMMIT = "71c806a838bdd7d517df19192a20f0c61b3ca29d"
src, out = sys.argv[1], sys.argv[2]
hlsl = open(os.path.join(src, "SMAA.hlsl"), encoding="latin-1").read().replace("\r", "").split("\n")


def lines(a, b):  # 1-based, inclusive
    return "\n".join(hlsl[a - 1:b])


def find(text, start=0):
    for i in range(start, len(hlsl)):
        if hlsl[i].startswith(text):
            return i + 1
    raise SystemExit("upstream changed: " + text)


def array(path):
    body = open(path, encoding="latin-1").read()
    body = body[body.index("{", body.index("unsigned char")):]
    return bytes(int(v, 16) for v in re.findall(r"0x([0-9a-fA-F]{2})", body))


area = array(os.path.join(src, "AreaTex.h"))
search = array(os.path.join(src, "SearchTex.h"))
assert len(area) == 160 * 560 * 2 and len(search) == 64 * 16, (len(area), len(search))

licence = lines(1, find(" */"))
weights_first = find("// Diagonal Search Functions") - 1
weights_last = find("// Neighborhood Blending Pixel Shader") - 2
movc = lines(find("void SMAAMovc(bool2"), find("void SMAAMovc(bool4") + 3)
weights = lines(weights_first, weights_last)

PRESETS = {
    "high": dict(file="SMAA.glsl", threshold="0.1", steps=16, diag=8, corner=25),
    "ultra": dict(file="SMAA_ULTRA.glsl", threshold="0.05", steps=32, diag=16, corner=25),
}

for name, p in PRESETS.items():
    text = f"""// SMAA 1x (Enhanced Subpixel Morphological Antialiasing) for mpv's gpu-next, preset {name}.
// A port of https://github.com/iryoku/smaa at commit {COMMIT}
// for Console: it runs on the luma plane of the capture picture, before any upscaler shader
// (as the FXAA shader does), in three passes: luma edge detection, blending weights (the
// upstream code unchanged, with its area and search textures embedded below), blending.
// Made by tools/make_smaa.py; change the preset there, not here.
//
// Preset {name}: threshold {p['threshold']}, {p['steps']} search steps, {p['diag']} diagonal steps, corner rounding {p['corner']}.
//
// The upstream licence (MIT):
{licence}

//!HOOK LUMA
//!BIND HOOKED
//!SAVE SMAA_EDGES
//!COMPONENTS 2
//!DESC SMAA {name} (edges)

#define SMAA_THRESHOLD {p['threshold']}
#define SMAA_LOCAL_CONTRAST_ADAPTATION_FACTOR 2.0

// SMAALumaEdgeDetectionPS: the plane is luma already.
vec4 hook() {{
    vec2 threshold = vec2(SMAA_THRESHOLD);
    float L = HOOKED_texOff(vec2(0.0, 0.0)).x;
    float Lleft = HOOKED_texOff(vec2(-1.0, 0.0)).x;
    float Ltop = HOOKED_texOff(vec2(0.0, -1.0)).x;

    vec4 delta;
    delta.xy = abs(L - vec2(Lleft, Ltop));
    vec2 edges = step(threshold, delta.xy);
    if (dot(edges, vec2(1.0)) == 0.0)
        return vec4(0.0);

    float Lright = HOOKED_texOff(vec2(1.0, 0.0)).x;
    float Lbottom = HOOKED_texOff(vec2(0.0, 1.0)).x;
    delta.zw = abs(L - vec2(Lright, Lbottom));
    vec2 maxDelta = max(delta.xy, delta.zw);

    float Lleftleft = HOOKED_texOff(vec2(-2.0, 0.0)).x;
    float Ltoptop = HOOKED_texOff(vec2(0.0, -2.0)).x;
    delta.zw = abs(vec2(Lleft, Ltop) - vec2(Lleftleft, Ltoptop));
    maxDelta = max(maxDelta.xy, delta.zw);
    float finalDelta = max(maxDelta.x, maxDelta.y);

    // Local contrast adaptation:
    edges.xy *= step(finalDelta, SMAA_LOCAL_CONTRAST_ADAPTATION_FACTOR * delta.xy);
    return vec4(edges, 0.0, 0.0);
}}

//!HOOK LUMA
//!BIND SMAA_EDGES
//!BIND SMAA_AREATEX
//!BIND SMAA_SEARCHTEX
//!SAVE SMAA_BLEND
//!COMPONENTS 4
//!DESC SMAA {name} (blending weights)

#define SMAA_MAX_SEARCH_STEPS {p['steps']}
#define SMAA_MAX_SEARCH_STEPS_DIAG {p['diag']}
#define SMAA_CORNER_ROUNDING {p['corner']}
#define SMAA_RT_METRICS vec4(SMAA_EDGES_pt, SMAA_EDGES_size)

// SMAA.hlsl in its GLSL mode:
#define SMAATexture2D(tex) sampler2D tex
#define SMAATexturePass2D(tex) tex
#define SMAASampleLevelZero(tex, coord) textureLod(tex, coord, 0.0)
#define SMAASampleLevelZeroPoint(tex, coord) textureLod(tex, coord, 0.0)
#define SMAASampleLevelZeroOffset(tex, coord, offset) textureLodOffset(tex, coord, 0.0, offset)
#define SMAASample(tex, coord) texture(tex, coord)
#define SMAASamplePoint(tex, coord) texture(tex, coord)
#define SMAASampleOffset(tex, coord, offset) texture(tex, coord, offset)
#define SMAA_FLATTEN
#define SMAA_BRANCH
#define lerp(a, b, t) mix(a, b, t)
#define saturate(a) clamp(a, 0.0, 1.0)
#define mad(a, b, c) (a * b + c)
#define float2 vec2
#define float3 vec3
#define float4 vec4
#define int2 ivec2
#define int3 ivec3
#define int4 ivec4
#define bool2 bvec2
#define bool3 bvec3
#define bool4 bvec4
#define SMAA_AREATEX_SELECT(sample) sample.rg
#define SMAA_SEARCHTEX_SELECT(sample) sample.r
#define SMAA_AREATEX_MAX_DISTANCE 16
#define SMAA_AREATEX_MAX_DISTANCE_DIAG 20
#define SMAA_AREATEX_PIXEL_SIZE (1.0 / float2(160.0, 560.0))
#define SMAA_AREATEX_SUBTEX_SIZE (1.0 / 7.0)
#define SMAA_SEARCHTEX_SIZE float2(66.0, 33.0)
#define SMAA_SEARCHTEX_PACKED_SIZE float2(64.0, 16.0)
#define SMAA_CORNER_ROUNDING_NORM (float(SMAA_CORNER_ROUNDING) / 100.0)

{movc}

// ---- SMAA.hlsl, lines {weights_first} to {weights_last}, unchanged ----
{weights}
// ---- end of the upstream code ----

vec4 hook() {{
    // SMAABlendingWeightCalculationVS, done per pixel (mpv hooks have no vertex stage):
    vec2 texcoord = SMAA_EDGES_pos;
    vec2 pixcoord = texcoord * SMAA_RT_METRICS.zw;
    vec4 offset[3];
    offset[0] = mad(SMAA_RT_METRICS.xyxy, float4(-0.25, -0.125,  1.25, -0.125), texcoord.xyxy);
    offset[1] = mad(SMAA_RT_METRICS.xyxy, float4(-0.125, -0.25, -0.125,  1.25), texcoord.xyxy);
    offset[2] = mad(SMAA_RT_METRICS.xxyy,
                    float4(-2.0, 2.0, -2.0, 2.0) * float(SMAA_MAX_SEARCH_STEPS),
                    float4(offset[0].xz, offset[1].yw));
    return SMAABlendingWeightCalculationPS(texcoord, pixcoord, offset, SMAA_EDGES_raw,
                                           SMAA_AREATEX, SMAA_SEARCHTEX, vec4(0.0));
}}

//!HOOK LUMA
//!BIND HOOKED
//!BIND SMAA_BLEND
//!DESC SMAA {name} (blending)

// SMAANeighborhoodBlendingPS on the luma plane.
vec4 hook() {{
    vec4 a;
    a.x = SMAA_BLEND_texOff(vec2(1.0, 0.0)).a;  // right
    a.y = SMAA_BLEND_texOff(vec2(0.0, 1.0)).g;  // below
    a.wz = SMAA_BLEND_texOff(vec2(0.0, 0.0)).xz; // above / left

    if (dot(a, vec4(1.0)) < 1e-5)
        return HOOKED_texOff(vec2(0.0, 0.0));

    bool h = max(a.x, a.z) > max(a.y, a.w); // horizontal weights larger than vertical
    vec4 blendingOffset = h ? vec4(a.x, 0.0, a.z, 0.0) : vec4(0.0, a.y, 0.0, a.w);
    vec2 blendingWeight = h ? a.xz : a.yw;
    blendingWeight /= dot(blendingWeight, vec2(1.0));

    // Bilinear filtering mixes the pixel with the chosen neighbour:
    vec4 color = blendingWeight.x * HOOKED_texOff(blendingOffset.xy);
    color += blendingWeight.y * HOOKED_texOff(-blendingOffset.zw);
    return color;
}}

//!TEXTURE SMAA_AREATEX
//!SIZE 160 560
//!FORMAT rg8
//!FILTER LINEAR
//!BORDER CLAMP
{area.hex()}

//!TEXTURE SMAA_SEARCHTEX
//!SIZE 64 16
//!FORMAT r8
//!FILTER LINEAR
//!BORDER CLAMP
{search.hex()}
"""
    with open(os.path.join(out, p["file"]), "w", encoding="utf-8") as f:
        f.write(text)
    print(p["file"], len(text), "bytes")
