// FXAA (fast approximate anti-aliasing) on mpv's luma plane, for Console.
// Written for this project after the published FXAA 3.11 quality steps
// (Timothy Lottes): find an edge, search along it to both ends, then sample
// the pixel shifted across the edge by how far it sits from the edge's end.
// Runs on the capture picture before any upscaler. MIT, like the project.

//!HOOK LUMA
//!BIND HOOKED
//!DESC FXAA (Luma, vor dem Upscaling)

#define EDGE_THRESHOLD_MIN 0.0312
#define EDGE_THRESHOLD_MAX 0.125
#define SUBPIXEL_QUALITY 0.75
#define ITERATIONS 12

float L(vec2 uv) { return HOOKED_tex(uv).x; }

float stepQuality(int i) {
    if (i < 6) return 1.5;
    if (i < 8) return 2.0;
    if (i < 10) return 4.0;
    return 8.0;
}

vec4 hook() {
    vec2 px = HOOKED_pt;
    vec2 pos = HOOKED_pos;
    vec4 centerTex = HOOKED_tex(pos);
    float lumaC = centerTex.x;

    float lumaD = L(pos + vec2(0.0, -px.y));
    float lumaU = L(pos + vec2(0.0,  px.y));
    float lumaLe = L(pos + vec2(-px.x, 0.0));
    float lumaR = L(pos + vec2( px.x, 0.0));

    float lumaMin = min(lumaC, min(min(lumaD, lumaU), min(lumaLe, lumaR)));
    float lumaMax = max(lumaC, max(max(lumaD, lumaU), max(lumaLe, lumaR)));
    float range = lumaMax - lumaMin;
    if (range < max(EDGE_THRESHOLD_MIN, lumaMax * EDGE_THRESHOLD_MAX))
        return centerTex;

    float lumaDL = L(pos + vec2(-px.x, -px.y));
    float lumaUR = L(pos + vec2( px.x,  px.y));
    float lumaUL = L(pos + vec2(-px.x,  px.y));
    float lumaDR = L(pos + vec2( px.x, -px.y));

    float lumaDownUp = lumaD + lumaU;
    float lumaLeftRight = lumaLe + lumaR;
    float lumaLeftCorners = lumaDL + lumaUL;
    float lumaDownCorners = lumaDL + lumaDR;
    float lumaRightCorners = lumaDR + lumaUR;
    float lumaUpCorners = lumaUR + lumaUL;

    float edgeH = abs(-2.0 * lumaLe + lumaLeftCorners)
                + abs(-2.0 * lumaC + lumaDownUp) * 2.0
                + abs(-2.0 * lumaR + lumaRightCorners);
    float edgeV = abs(-2.0 * lumaU + lumaUpCorners)
                + abs(-2.0 * lumaC + lumaLeftRight) * 2.0
                + abs(-2.0 * lumaD + lumaDownCorners);
    bool isHorizontal = edgeH >= edgeV;

    float luma1 = isHorizontal ? lumaD : lumaLe;
    float luma2 = isHorizontal ? lumaU : lumaR;
    float gradient1 = luma1 - lumaC;
    float gradient2 = luma2 - lumaC;
    bool is1Steepest = abs(gradient1) >= abs(gradient2);
    float gradientScaled = 0.25 * max(abs(gradient1), abs(gradient2));

    float stepLength = isHorizontal ? px.y : px.x;
    float lumaLocalAverage;
    if (is1Steepest) {
        stepLength = -stepLength;
        lumaLocalAverage = 0.5 * (luma1 + lumaC);
    } else {
        lumaLocalAverage = 0.5 * (luma2 + lumaC);
    }

    vec2 currentUv = pos;
    if (isHorizontal) currentUv.y += stepLength * 0.5;
    else              currentUv.x += stepLength * 0.5;

    vec2 offset = isHorizontal ? vec2(px.x, 0.0) : vec2(0.0, px.y);
    vec2 uv1 = currentUv - offset;
    vec2 uv2 = currentUv + offset;

    float lumaEnd1 = L(uv1) - lumaLocalAverage;
    float lumaEnd2 = L(uv2) - lumaLocalAverage;
    bool reached1 = abs(lumaEnd1) >= gradientScaled;
    bool reached2 = abs(lumaEnd2) >= gradientScaled;
    if (!reached1) uv1 -= offset;
    if (!reached2) uv2 += offset;

    for (int i = 2; i < ITERATIONS; i++) {
        if (reached1 && reached2) break;
        if (!reached1) lumaEnd1 = L(uv1) - lumaLocalAverage;
        if (!reached2) lumaEnd2 = L(uv2) - lumaLocalAverage;
        reached1 = abs(lumaEnd1) >= gradientScaled;
        reached2 = abs(lumaEnd2) >= gradientScaled;
        if (!reached1) uv1 -= offset * stepQuality(i);
        if (!reached2) uv2 += offset * stepQuality(i);
    }

    float distance1 = isHorizontal ? (pos.x - uv1.x) : (pos.y - uv1.y);
    float distance2 = isHorizontal ? (uv2.x - pos.x) : (uv2.y - pos.y);
    bool isDirection1 = distance1 < distance2;
    float distanceFinal = min(distance1, distance2);
    float edgeThickness = distance1 + distance2;
    float pixelOffset = -distanceFinal / edgeThickness + 0.5;

    bool isLumaCenterSmaller = lumaC < lumaLocalAverage;
    bool correctVariation = ((isDirection1 ? lumaEnd1 : lumaEnd2) < 0.0) != isLumaCenterSmaller;
    float finalOffset = correctVariation ? pixelOffset : 0.0;

    float lumaAverage = (1.0 / 12.0) * (2.0 * (lumaDownUp + lumaLeftRight)
                      + lumaLeftCorners + lumaRightCorners);
    float sub1 = clamp(abs(lumaAverage - lumaC) / range, 0.0, 1.0);
    float sub2 = (-2.0 * sub1 + 3.0) * sub1 * sub1;
    float subFinal = sub2 * sub2 * SUBPIXEL_QUALITY;
    finalOffset = max(finalOffset, subFinal);

    vec2 finalUv = pos;
    if (isHorizontal) finalUv.y += finalOffset * stepLength;
    else              finalUv.x += finalOffset * stepLength;

    vec4 res = centerTex;
    res.x = L(finalUv);
    return res;
}
