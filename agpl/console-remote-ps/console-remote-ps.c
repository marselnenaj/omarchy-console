// SPDX-License-Identifier: AGPL-3.0-only
//
// console-remote-ps: PlayStation Remote Play as a plain stream on stdout, for Console's player.
//
//   console-remote-ps --host 192.168.178.25 [--nickname PS5-680] | mpv -
//
// It reads the linked console from chiaki-ng's Chiaki.conf, wakes the console if it rests, opens
// a Remote Play session with libchiaki and writes video (H.265 or H.264, as the console sends
// it, not re-encoded) and audio (Opus, as sent) into one stream on stdout. Game controllers
// found by SDL2 are sent to the console. It ends when stdout closes or on SIGTERM/SIGINT.
//
// This program links libchiaki of chiaki-ng (https://github.com/streetpea/chiaki-ng, AGPL-3.0
// only with an OpenSSL exception) and follows its gui/src/controllermanager.cpp for the
// controller mapping, so it carries the same licence. It is a separate program; the MIT-licensed
// Console plugin only starts it.
//
// Keys from Chiaki.conf are never printed.

#include <chiaki/session.h>
#include <chiaki/discovery.h>
#include <chiaki/controller.h>
#include <chiaki/orientation.h>
#include <chiaki/log.h>
#include <chiaki/streamconnection.h>
#include <chiaki/videoreceiver.h>

#include <libavformat/avformat.h>
#include <libavutil/opt.h>
#include <SDL2/SDL.h>
#include <opus/opus.h>
#include <poll.h>
#include <sys/stat.h>
#include <sys/wait.h>

#include <ctype.h>
#include <errno.h>
#include <fcntl.h>
#include <getopt.h>
#include <netdb.h>
#include <pthread.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define PS_TOUCHPAD_MAX_X 1920
#define PS_TOUCHPAD_MAX_Y 1079
#define MAX_PADS 4

enum { EXIT_OK = 0, EXIT_USAGE = 2, EXIT_NOT_LINKED = 3, EXIT_UNREACHABLE = 4, EXIT_SESSION = 5, EXIT_PIN = 6 };

static struct
{
	const char *host, *nickname, *conf, *status_path, *format, *passcode_file, *selftest_hold;
	int width, height, fps, bitrate;
	ChiakiCodec codec;
	bool no_audio, no_pads, verbose, sleep_on_exit, no_wake, motion, probe;
	const char *selftest_video, *selftest_audio;
	const char *audio_mode;   // "play" (through pacat, as the capture path does), "mux" (into the stream) or "off"
	int wake_timeout;
} opt = { .format = "nut", .fps = 60, .height = 1080, .codec = CHIAKI_CODEC_H265, .wake_timeout = 60, .motion = true, .audio_mode = "play" };

// ---------------------------------------------------------------------------------------------
// state shared between the threads

static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static volatile sig_atomic_t want_quit = 0;
static bool session_ended = false, session_connected = false, pin_requested = false, pin_wrong = false;
static char passcode[32] = "";   // from --passcode-file; never printed, wiped after use
static int exit_code_hint = 0;
static char end_reason[160] = "";
static bool end_is_error = false;
static const char *phase = "starting";

static ChiakiSession session;
static bool session_running = false;

static struct
{
	AVFormatContext *ctx;
	AVStream *video, *audio;
	bool header_written, failed;
	uint8_t *params; size_t params_size;     // SPS/PPS(/VPS) of the current profile, Annex B
	bool params_pending;                      // put them in front of the next frame
	ChiakiAudioHeader audio_header; bool have_audio;
	int64_t audio_next_us;
	uint64_t video_frames, video_bytes, audio_packets, frames_lost, keyframes;
	int64_t last_video_us, first_video_us;
} mux;

// Audio played by this program: Opus decoded and piped into pacat, the same client the capture
// path uses, so the sound shows up as "Console" with a small buffer and mpv stays video only.
static struct { OpusDecoder *dec; int fd; pid_t pid; int channels; uint64_t dropped; } player = { .fd = -1 };

static int64_t now_us(void)
{
	struct timespec ts;
	clock_gettime(CLOCK_MONOTONIC, &ts);
	return (int64_t)ts.tv_sec * 1000000 + ts.tv_nsec / 1000;
}

static void say(const char *fmt, ...)
{
	va_list ap;
	va_start(ap, fmt);
	fputs("console-remote-ps: ", stderr);
	vfprintf(stderr, fmt, ap);
	fputc('\n', stderr);
	va_end(ap);
}

static void log_cb(ChiakiLogLevel level, const char *msg, void *user)
{
	(void)user;
	// libchiaki's hex dumps of received messages are never passed on
	const char *p = msg;
	while(*p == ' ') p++;
	bool dump = (p != msg && isxdigit((unsigned char)*p)) || !strncmp(msg, "offset ", 7);
	if(!dump && (level == CHIAKI_LOG_ERROR || level == CHIAKI_LOG_WARNING || opt.verbose))
		fprintf(stderr, "chiaki[%c] %s\n", chiaki_log_level_char(level), msg);
}

// with `lock` held
static void set_end_locked(const char *reason, bool error)
{
	if(!session_ended)
	{
		session_ended = true;
		end_is_error = error;
		snprintf(end_reason, sizeof(end_reason), "%s", reason ? reason : "");
	}
}

static void set_end(const char *reason, bool error)
{
	pthread_mutex_lock(&lock);
	set_end_locked(reason, error);
	pthread_mutex_unlock(&lock);
}

// ---------------------------------------------------------------------------------------------
// Chiaki.conf: the [registered_hosts] array of a QSettings ini file

// One value as QSettings wrote it: quotes, \x.. \0.. and letter escapes, @ByteArray(...).
static size_t ini_unescape(const char *raw, uint8_t *out, size_t out_size)
{
	size_t n = 0;
	for(const char *p = raw; *p && n < out_size; )
	{
		if(*p == '"') { p++; continue; }
		if(*p == '\\' && p[1])
		{
			char c = p[1];
			if(c == 'x')
			{
				unsigned v = 0; p += 2;
				while(isxdigit((unsigned char)*p)) { v = v * 16 + (unsigned)(isdigit((unsigned char)*p) ? *p - '0' : (tolower((unsigned char)*p) - 'a' + 10)); p++; }
				out[n++] = (uint8_t)v;
				continue;
			}
			if(c >= '0' && c <= '7')
			{
				unsigned v = 0; p++;
				while(*p >= '0' && *p <= '7') { v = v * 8 + (unsigned)(*p - '0'); p++; }
				out[n++] = (uint8_t)v;
				continue;
			}
			const char *from = "abfnrtv\"\\", *to = "\a\b\f\n\r\t\v\"\\";
			const char *hit = strchr(from, c);
			out[n++] = hit ? (uint8_t)to[hit - from] : (uint8_t)c;
			p += 2;
			continue;
		}
		out[n++] = (uint8_t)*p++;
	}
	return n;
}

static size_t ini_bytes(const char *raw, uint8_t *out, size_t out_size)
{
	uint8_t tmp[512];
	size_t n = ini_unescape(raw, tmp, sizeof(tmp));
	static const char prefix[] = "@ByteArray(";
	size_t pl = sizeof(prefix) - 1;
	if(n < pl + 1 || memcmp(tmp, prefix, pl) || tmp[n - 1] != ')')
		return 0;
	n -= pl + 1;
	if(n > out_size)
		return 0;
	memcpy(out, tmp + pl, n);
	return n;
}

typedef struct { bool have_regist, have_key; char regist_key[16]; uint8_t rp_key[16]; long target; char nickname[64]; } LinkedHost;

static bool load_linked_host(const char *path, const char *want_nickname, LinkedHost *found)
{
	FILE *f = fopen(path, "r");
	if(!f)
		return false;
	LinkedHost hosts[16];
	memset(hosts, 0, sizeof(hosts));
	char *line = NULL; size_t cap = 0; bool in_section = false; int count = 0;
	while(getline(&line, &cap, f) >= 0)
	{
		size_t len = strlen(line);
		while(len && (line[len - 1] == '\n' || line[len - 1] == '\r')) line[--len] = 0;
		if(line[0] == '[') { in_section = !strcmp(line, "[registered_hosts]"); continue; }
		if(!in_section)
			continue;
		char *eq = strchr(line, '=');
		char *sep = strchr(line, '\\');
		if(!eq || !sep || sep > eq)
			continue;
		int index = atoi(line);
		if(index < 1 || index > 16)
			continue;
		if(index > count) count = index;
		LinkedHost *h = &hosts[index - 1];
		*eq = 0;
		const char *key = sep + 1, *value = eq + 1;
		if(!strcmp(key, "rp_regist_key")) h->have_regist = ini_bytes(value, (uint8_t *)h->regist_key, 16) == 16;
		else if(!strcmp(key, "rp_key")) h->have_key = ini_bytes(value, h->rp_key, 16) == 16;
		else if(!strcmp(key, "target")) h->target = atol(value);
		else if(!strcmp(key, "server_nickname"))
		{
			size_t n = ini_unescape(value, (uint8_t *)h->nickname, sizeof(h->nickname) - 1);
			h->nickname[n] = 0;
		}
	}
	free(line);
	fclose(f);
	for(int i = 0; i < count; i++)
	{
		if(!hosts[i].have_regist || !hosts[i].have_key)
			continue;
		if(want_nickname && strcmp(want_nickname, hosts[i].nickname))
			continue;
		*found = hosts[i];
		memset(hosts, 0, sizeof(hosts));
		return true;
	}
	memset(hosts, 0, sizeof(hosts));
	return false;
}

// ---------------------------------------------------------------------------------------------
// the stream on stdout

static int stdout_write(void *opaque, const uint8_t *buf, int size)
{
	(void)opaque;
	int done = 0;
	while(done < size)
	{
		ssize_t r = write(STDOUT_FILENO, buf + done, (size_t)(size - done));
		if(r < 0)
		{
			if(errno == EINTR)
				continue;
			return AVERROR(errno);   // EPIPE: the player is gone
		}
		done += (int)r;
	}
	return size;
}

static void status_write(void);

// Called with the mux lock held. Needs the video parameter sets; audio may still be unknown.
static bool mux_open(void)
{
	if(mux.header_written || mux.failed)
		return mux.header_written;
	if(!mux.params_size)
		return false;
	if(!strcmp(opt.audio_mode, "mux") && !mux.have_audio && mux.video_frames < 30)
		return false;  // give the audio header half a second to show up

	if(avformat_alloc_output_context2(&mux.ctx, NULL, opt.format, NULL) < 0 || !mux.ctx)
		goto fail;
	uint8_t *iobuf = av_malloc(1 << 16);
	mux.ctx->pb = avio_alloc_context(iobuf, 1 << 16, 1, NULL, NULL, stdout_write, NULL);
	if(!mux.ctx->pb)
		goto fail;
	mux.ctx->pb->seekable = 0;
	mux.ctx->flags |= AVFMT_FLAG_FLUSH_PACKETS | AVFMT_FLAG_CUSTOM_IO;
	mux.ctx->max_interleave_delta = 0;

	mux.video = avformat_new_stream(mux.ctx, NULL);
	AVCodecParameters *vp = mux.video->codecpar;
	vp->codec_type = AVMEDIA_TYPE_VIDEO;
	vp->codec_id = chiaki_codec_is_h265(opt.codec) ? AV_CODEC_ID_HEVC : AV_CODEC_ID_H264;
	vp->width = opt.width;
	vp->height = opt.height;
	vp->extradata = av_mallocz(mux.params_size + AV_INPUT_BUFFER_PADDING_SIZE);
	memcpy(vp->extradata, mux.params, mux.params_size);
	vp->extradata_size = (int)mux.params_size;
	mux.video->time_base = (AVRational){ 1, 1000000 };
	mux.video->avg_frame_rate = mux.video->r_frame_rate = (AVRational){ opt.fps, 1 };

	if(mux.have_audio)
	{
		mux.audio = avformat_new_stream(mux.ctx, NULL);
		AVCodecParameters *ap = mux.audio->codecpar;
		ap->codec_type = AVMEDIA_TYPE_AUDIO;
		ap->codec_id = AV_CODEC_ID_OPUS;
		ap->sample_rate = (int)mux.audio_header.rate;
		av_channel_layout_default(&ap->ch_layout, mux.audio_header.channels);
		ap->frame_size = (int)mux.audio_header.frame_size;
		uint8_t head[19] = { 'O', 'p', 'u', 's', 'H', 'e', 'a', 'd', 1, mux.audio_header.channels, 0, 0,
			(uint8_t)(mux.audio_header.rate), (uint8_t)(mux.audio_header.rate >> 8), (uint8_t)(mux.audio_header.rate >> 16), (uint8_t)(mux.audio_header.rate >> 24), 0, 0, 0 };
		ap->extradata = av_mallocz(sizeof(head) + AV_INPUT_BUFFER_PADDING_SIZE);
		memcpy(ap->extradata, head, sizeof(head));
		ap->extradata_size = sizeof(head);
		mux.audio->time_base = (AVRational){ 1, 1000000 };
	}

	AVDictionary *o = NULL;
	av_dict_set(&o, "flush_packets", "1", 0);
	if(!strcmp(opt.format, "matroska")) { av_dict_set(&o, "live", "1", 0); av_dict_set(&o, "cluster_time_limit", "0", 0); }
	if(!strcmp(opt.format, "mpegts")) { av_dict_set(&o, "pes_payload_size", "0", 0); av_dict_set(&o, "muxdelay", "0", 0); av_dict_set(&o, "muxpreload", "0", 0); }
	if(!strcmp(opt.format, "nut")) av_dict_set(&o, "write_index", "0", 0);
	int r = avformat_write_header(mux.ctx, &o);
	av_dict_free(&o);
	if(r < 0)
		goto fail;
	avio_flush(mux.ctx->pb);
	mux.header_written = true;
	return true;
fail:
	mux.failed = true;
	set_end_locked("cannot write the stream (player gone?)", false);
	return false;
}

static void mux_packet(AVStream *st, const uint8_t *data, size_t size, int64_t pts_us, int64_t duration_us, bool key)
{
	AVPacket *pkt = av_packet_alloc();
	if(!pkt || av_new_packet(pkt, (int)size) < 0)
	{
		av_packet_free(&pkt);
		return;
	}
	memcpy(pkt->data, data, size);
	pkt->stream_index = st->index;
	pkt->pts = pkt->dts = av_rescale_q(pts_us, (AVRational){ 1, 1000000 }, st->time_base);
	pkt->duration = av_rescale_q(duration_us, (AVRational){ 1, 1000000 }, st->time_base);
	if(key)
		pkt->flags |= AV_PKT_FLAG_KEY;
	int r = av_write_frame(mux.ctx, pkt);
	if(r >= 0)
		r = av_write_frame(mux.ctx, NULL);   // flush the muxer
	if(r >= 0)
		avio_flush(mux.ctx->pb);
	av_packet_free(&pkt);
	if(r < 0 || mux.ctx->pb->error)
	{
		mux.failed = true;
		set_end_locked("the player closed the stream", false);
	}
}

// Is there a keyframe (IDR/IRAP) or a parameter set in this Annex B buffer?
static void scan_nals(const uint8_t *b, size_t n, bool hevc, bool *key, bool *params)
{
	*key = *params = false;
	for(size_t i = 0; i + 4 < n; i++)
	{
		if(b[i] || b[i + 1])
			continue;
		size_t s = 0;
		if(b[i + 2] == 1) s = i + 3;
		else if(b[i + 2] == 0 && b[i + 3] == 1) s = i + 4;
		if(!s || s >= n)
			continue;
		if(hevc)
		{
			int t = (b[s] >> 1) & 0x3f;
			if(t >= 16 && t <= 21) *key = true;
			if(t >= 32 && t <= 34) *params = true;
		}
		else
		{
			int t = b[s] & 0x1f;
			if(t == 5) *key = true;
			if(t == 7 || t == 8) *params = true;
		}
		i = s;
	}
}

// Where the first picture (slice) NAL starts; everything before it is parameter sets.
static size_t first_slice(const uint8_t *b, size_t n, bool hevc)
{
	for(size_t i = 0; i + 4 < n; i++)
	{
		if(b[i] || b[i + 1])
			continue;
		size_t s = 0;
		if(b[i + 2] == 1) s = i + 3;
		else if(b[i + 2] == 0 && b[i + 3] == 1) s = i + 4;
		if(!s || s >= n)
			continue;
		int t = hevc ? (b[s] >> 1) & 0x3f : b[s] & 0x1f;
		if(hevc ? t < 32 : (t >= 1 && t <= 5))
			return i;
		i = s;
	}
	return 0;
}

// libchiaki calls this for every video frame (and first with the parameter sets of a profile).
static bool video_cb(uint8_t *buf, size_t size, int32_t frames_lost, bool recovered, void *user)
{
	(void)user; (void)recovered;
	int64_t t = now_us();
	bool hevc = chiaki_codec_is_h265(opt.codec), key, params;
	scan_nals(buf, size, hevc, &key, &params);
	pthread_mutex_lock(&lock);
	if(frames_lost > 0)
		mux.frames_lost += (uint64_t)frames_lost;
	if(params && !key)
	{
		// the header of a (new) profile: keep it for the stream header and for the next frame
		free(mux.params);
		mux.params = malloc(size);
		memcpy(mux.params, buf, size);
		mux.params_size = size;
		mux.params_pending = true;
		pthread_mutex_unlock(&lock);
		return true;
	}
	if(params && key && !mux.params_size)
	{
		// a keyframe that brings its own parameter sets, and none were announced before
		size_t cut = first_slice(buf, size, hevc);
		if(cut)
		{
			mux.params = malloc(cut);
			memcpy(mux.params, buf, cut);
			mux.params_size = cut;
		}
	}
	mux.video_frames++;
	mux.video_bytes += size;
	if(key) mux.keyframes++;
	mux.last_video_us = t;
	if(!mux.first_video_us) mux.first_video_us = t;
	if(!mux.failed && mux_open())
	{
		if(mux.params_pending && key && !params)
		{
			uint8_t *joined = malloc(mux.params_size + size);
			memcpy(joined, mux.params, mux.params_size);
			memcpy(joined + mux.params_size, buf, size);
			mux_packet(mux.video, joined, mux.params_size + size, t, 1000000 / opt.fps, true);
			free(joined);
			mux.params_pending = false;
		}
		else
		{
			if(key) mux.params_pending = false;
			mux_packet(mux.video, buf, size, t, 1000000 / opt.fps, key);
		}
	}
	pthread_mutex_unlock(&lock);
	return true;
}

static void player_start(const ChiakiAudioHeader *h)
{
	int err = 0;
	player.channels = h->channels;
	player.dec = opus_decoder_create((opus_int32)h->rate, h->channels, &err);
	if(!player.dec)
		return;
	int fds[2];
	if(pipe(fds) < 0)
		return;
	pid_t pid = fork();
	if(pid == 0)
	{
		dup2(fds[0], STDIN_FILENO);
		int null = open("/dev/null", O_WRONLY);
		if(null >= 0) dup2(null, STDOUT_FILENO);   // never into the video stream
		close(fds[0]); close(fds[1]);
		const char *custom = getenv("CONSOLE_REMOTE_AUDIO_CMD");   // for tests: a shell command that reads s16le PCM
		if(custom && *custom)
			execl("/bin/sh", "sh", "-c", custom, (char *)NULL);
		char rate[24], channels[24];
		snprintf(rate, sizeof(rate), "--rate=%u", h->rate);
		snprintf(channels, sizeof(channels), "--channels=%u", h->channels);
		execlp("pacat", "pacat", "--raw", "--format=s16le", rate, channels, "--latency-msec=15", "--process-time-msec=5",
			"--client-name=Console", "--property=media.name=Console", "--property=application.icon_name=input-gaming", (char *)NULL);
		_exit(127);
	}
	close(fds[0]);
	if(pid < 0) { close(fds[1]); return; }
	fcntl(fds[1], F_SETFL, O_NONBLOCK);   // a stuck sound server must never hold up the stream
	fcntl(fds[1], F_SETFD, FD_CLOEXEC);
	player.pid = pid;
	player.fd = fds[1];
}

static void player_stop(void)
{
	if(player.fd >= 0) close(player.fd);
	player.fd = -1;
	if(player.pid > 0)
	{
		kill(player.pid, SIGTERM);
		waitpid(player.pid, NULL, 0);
		player.pid = 0;
	}
	if(player.dec) opus_decoder_destroy(player.dec);
	player.dec = NULL;
}

static void audio_header_cb(ChiakiAudioHeader *header, void *user)
{
	(void)user;
	pthread_mutex_lock(&lock);
	mux.audio_header = *header;
	if(!strcmp(opt.audio_mode, "mux"))
		mux.have_audio = true;
	else if(!strcmp(opt.audio_mode, "play") && player.fd < 0 && !player.dec)
		player_start(header);
	pthread_mutex_unlock(&lock);
}

static void audio_frame_cb(uint8_t *buf, size_t size, void *user)
{
	(void)user;
	int64_t t = now_us();
	pthread_mutex_lock(&lock);
	mux.audio_packets++;
	if(player.dec && player.fd >= 0)
	{
		opus_int16 pcm[5760 * 2];
		int n = opus_decode(player.dec, buf, (opus_int32)size, pcm, 5760, 0);
		if(n > 0)
		{
			size_t bytes = (size_t)n * (size_t)player.channels * sizeof(opus_int16);
			ssize_t w = write(player.fd, pcm, bytes);
			if(w < 0 && errno == EPIPE) { close(player.fd); player.fd = -1; }   // pacat is gone: go on without sound
			else if(w < (ssize_t)bytes) player.dropped++;
		}
	}
	if(mux.header_written && mux.audio && !mux.failed)
	{
		int64_t dur = (int64_t)mux.audio_header.frame_size * 1000000 / (mux.audio_header.rate ? mux.audio_header.rate : 48000);
		// timestamps count samples; follow the clock again when they drift apart
		if(!mux.audio_next_us || llabs(mux.audio_next_us - t) > 60000)
			mux.audio_next_us = t;
		mux_packet(mux.audio, buf, size, mux.audio_next_us, dur, true);
		mux.audio_next_us += dur;
	}
	pthread_mutex_unlock(&lock);
}

// ---------------------------------------------------------------------------------------------
// game controllers (after chiaki-ng gui/src/controllermanager.cpp)

typedef struct
{
	SDL_GameController *pad; SDL_JoystickID id;
	ChiakiControllerState state;
	ChiakiOrientationTracker orient; ChiakiAccelNewZero accel_zero, real_accel;
	int8_t touch_id[2]; bool touch_used[2];
} Pad;
static Pad pads[MAX_PADS];
static int pad_count = 0;
static volatile int rumble_left = -1, rumble_right = -1;

static Pad *pad_by_id(SDL_JoystickID id)
{
	for(int i = 0; i < MAX_PADS; i++)
		if(pads[i].pad && pads[i].id == id)
			return &pads[i];
	return NULL;
}

static void pad_open(int device)
{
	if(!SDL_IsGameController(device))
		return;
	for(int i = 0; i < MAX_PADS; i++)
	{
		if(pads[i].pad)
			continue;
		SDL_GameController *c = SDL_GameControllerOpen(device);
		if(!c)
			return;
		Pad *p = &pads[i];
		memset(p, 0, sizeof(*p));
		p->pad = c;
		p->id = SDL_JoystickInstanceID(SDL_GameControllerGetJoystick(c));
		chiaki_controller_state_set_idle(&p->state);
		chiaki_orientation_tracker_init(&p->orient);
		chiaki_accel_new_zero_set_inactive(&p->accel_zero, false);
		chiaki_accel_new_zero_set_inactive(&p->real_accel, true);
		if(opt.motion)
		{
			if(SDL_GameControllerHasSensor(c, SDL_SENSOR_ACCEL)) SDL_GameControllerSetSensorEnabled(c, SDL_SENSOR_ACCEL, SDL_TRUE);
			if(SDL_GameControllerHasSensor(c, SDL_SENSOR_GYRO)) SDL_GameControllerSetSensorEnabled(c, SDL_SENSOR_GYRO, SDL_TRUE);
		}
		pad_count++;
		say("controller: %s", SDL_GameControllerName(c));
		return;
	}
}

static void pad_close(SDL_JoystickID id)
{
	Pad *p = pad_by_id(id);
	if(!p)
		return;
	SDL_GameControllerClose(p->pad);
	memset(p, 0, sizeof(*p));
	pad_count--;
	say("controller removed");
}

static uint32_t pad_button(Uint8 b)
{
	switch(b)
	{
		case SDL_CONTROLLER_BUTTON_A: return CHIAKI_CONTROLLER_BUTTON_CROSS;
		case SDL_CONTROLLER_BUTTON_B: return CHIAKI_CONTROLLER_BUTTON_MOON;
		case SDL_CONTROLLER_BUTTON_X: return CHIAKI_CONTROLLER_BUTTON_BOX;
		case SDL_CONTROLLER_BUTTON_Y: return CHIAKI_CONTROLLER_BUTTON_PYRAMID;
		case SDL_CONTROLLER_BUTTON_DPAD_LEFT: return CHIAKI_CONTROLLER_BUTTON_DPAD_LEFT;
		case SDL_CONTROLLER_BUTTON_DPAD_RIGHT: return CHIAKI_CONTROLLER_BUTTON_DPAD_RIGHT;
		case SDL_CONTROLLER_BUTTON_DPAD_UP: return CHIAKI_CONTROLLER_BUTTON_DPAD_UP;
		case SDL_CONTROLLER_BUTTON_DPAD_DOWN: return CHIAKI_CONTROLLER_BUTTON_DPAD_DOWN;
		case SDL_CONTROLLER_BUTTON_LEFTSHOULDER: return CHIAKI_CONTROLLER_BUTTON_L1;
		case SDL_CONTROLLER_BUTTON_RIGHTSHOULDER: return CHIAKI_CONTROLLER_BUTTON_R1;
		case SDL_CONTROLLER_BUTTON_LEFTSTICK: return CHIAKI_CONTROLLER_BUTTON_L3;
		case SDL_CONTROLLER_BUTTON_RIGHTSTICK: return CHIAKI_CONTROLLER_BUTTON_R3;
		case SDL_CONTROLLER_BUTTON_START: return CHIAKI_CONTROLLER_BUTTON_OPTIONS;
		case SDL_CONTROLLER_BUTTON_BACK: return CHIAKI_CONTROLLER_BUTTON_SHARE;
		case SDL_CONTROLLER_BUTTON_GUIDE: return CHIAKI_CONTROLLER_BUTTON_PS;
		case SDL_CONTROLLER_BUTTON_TOUCHPAD: return CHIAKI_CONTROLLER_BUTTON_TOUCHPAD;
		default: return 0;
	}
}

static void pads_send(void)
{
	ChiakiControllerState all;
	chiaki_controller_state_set_idle(&all);
	for(int i = 0; i < MAX_PADS; i++)
		if(pads[i].pad)
			chiaki_controller_state_or(&all, &all, &pads[i].state);
	pthread_mutex_lock(&lock);
	bool ok = session_running && session_connected;
	pthread_mutex_unlock(&lock);
	if(ok)
		chiaki_session_set_controller_state(&session, &all);
}

static bool pad_event(const SDL_Event *e)
{
	Pad *p;
	switch(e->type)
	{
		case SDL_CONTROLLERDEVICEADDED: pad_open(e->cdevice.which); return true;
		case SDL_CONTROLLERDEVICEREMOVED: pad_close(e->cdevice.which); return true;
		case SDL_CONTROLLERBUTTONDOWN:
		case SDL_CONTROLLERBUTTONUP:
			if(!(p = pad_by_id(e->cbutton.which))) return false;
			if(e->type == SDL_CONTROLLERBUTTONDOWN) p->state.buttons |= pad_button(e->cbutton.button);
			else p->state.buttons &= ~pad_button(e->cbutton.button);
			return true;
		case SDL_CONTROLLERAXISMOTION:
			if(!(p = pad_by_id(e->caxis.which))) return false;
			switch(e->caxis.axis)
			{
				case SDL_CONTROLLER_AXIS_TRIGGERLEFT: p->state.l2_state = (uint8_t)(e->caxis.value >> 7); break;
				case SDL_CONTROLLER_AXIS_TRIGGERRIGHT: p->state.r2_state = (uint8_t)(e->caxis.value >> 7); break;
				case SDL_CONTROLLER_AXIS_LEFTX: p->state.left_x = e->caxis.value; break;
				case SDL_CONTROLLER_AXIS_LEFTY: p->state.left_y = e->caxis.value; break;
				case SDL_CONTROLLER_AXIS_RIGHTX: p->state.right_x = e->caxis.value; break;
				case SDL_CONTROLLER_AXIS_RIGHTY: p->state.right_y = e->caxis.value; break;
				default: return false;
			}
			return true;
		case SDL_CONTROLLERSENSORUPDATE:
			if(!(p = pad_by_id(e->csensor.which))) return false;
			if(e->csensor.sensor == SDL_SENSOR_ACCEL)
			{
				float ax = e->csensor.data[0] / SDL_STANDARD_GRAVITY, ay = e->csensor.data[1] / SDL_STANDARD_GRAVITY, az = e->csensor.data[2] / SDL_STANDARD_GRAVITY;
				chiaki_accel_new_zero_set_active(&p->real_accel, ax, ay, az, true);
				chiaki_orientation_tracker_update(&p->orient, p->state.gyro_x, p->state.gyro_y, p->state.gyro_z, ax, ay, az, &p->accel_zero, false, e->csensor.timestamp * 1000);
			}
			else if(e->csensor.sensor == SDL_SENSOR_GYRO)
				chiaki_orientation_tracker_update(&p->orient, e->csensor.data[0], e->csensor.data[1], e->csensor.data[2],
					p->state.accel_x, p->state.accel_y, p->state.accel_z, &p->accel_zero, true, e->csensor.timestamp * 1000);
			else
				return false;
			chiaki_orientation_tracker_apply_to_controller_state(&p->orient, &p->state);
			return true;
		case SDL_CONTROLLERTOUCHPADDOWN:
		case SDL_CONTROLLERTOUCHPADMOTION:
		case SDL_CONTROLLERTOUCHPADUP:
		{
			if(!(p = pad_by_id(e->ctouchpad.which))) return false;
			int f = e->ctouchpad.finger;
			if(f < 0 || f > 1) return false;
			uint16_t x = (uint16_t)(e->ctouchpad.x * PS_TOUCHPAD_MAX_X), y = (uint16_t)(e->ctouchpad.y * PS_TOUCHPAD_MAX_Y);
			if(e->type == SDL_CONTROLLERTOUCHPADUP)
			{
				if(p->touch_used[f]) chiaki_controller_state_stop_touch(&p->state, (uint8_t)p->touch_id[f]);
				p->touch_used[f] = false;
			}
			else if(!p->touch_used[f])
			{
				int8_t id = chiaki_controller_state_start_touch(&p->state, x, y);
				if(id >= 0) { p->touch_id[f] = id; p->touch_used[f] = true; }
			}
			else
				chiaki_controller_state_set_touch_pos(&p->state, (uint8_t)p->touch_id[f], x, y);
			return true;
		}
		default: return false;
	}
}

// ---------------------------------------------------------------------------------------------
// session

static void event_cb(ChiakiEvent *event, void *user)
{
	(void)user;
	switch(event->type)
	{
		case CHIAKI_EVENT_CONNECTED:
			pthread_mutex_lock(&lock);
			session_connected = true;
			pin_requested = pin_wrong = false;
			phase = "streaming";
			pthread_mutex_unlock(&lock);
			say("connected");
			break;
		case CHIAKI_EVENT_LOGIN_PIN_REQUEST:
			if(passcode[0] && !event->login_pin_request.pin_incorrect)
			{
				chiaki_session_set_login_pin(&session, (const uint8_t *)passcode, strlen(passcode));
				memset(passcode, 0, sizeof(passcode));
				say("the console asked for the login passcode; sent the stored one");
			}
			else
			{
				memset(passcode, 0, sizeof(passcode));
				pthread_mutex_lock(&lock);
				pin_requested = true;
				pin_wrong = event->login_pin_request.pin_incorrect;
				phase = "login_pin";
				pthread_mutex_unlock(&lock);
				say(event->login_pin_request.pin_incorrect ? "the console says the login passcode is wrong" : "the console asks for the login passcode of the user (send \"pin DIGITS\" on stdin)");
			}
			break;
		case CHIAKI_EVENT_RUMBLE:
			rumble_left = event->rumble.left;
			rumble_right = event->rumble.right;
			break;
		case CHIAKI_EVENT_QUIT:
		{
			char text[160];
			bool error = chiaki_quit_reason_is_error(event->quit.reason);
			snprintf(text, sizeof(text), "%s%s%s", chiaki_quit_reason_string(event->quit.reason),
				event->quit.reason_str ? ": " : "", event->quit.reason_str ? event->quit.reason_str : "");
			say("session ended: %s", text);
			set_end(text, error);
			break;
		}
		default:
			break;
	}
}

typedef struct { pthread_mutex_t m; pthread_cond_t c; bool got; ChiakiDiscoveryHostState state; } Probe;

static void probe_cb(ChiakiDiscoveryHost *host, void *user)
{
	Probe *p = user;
	pthread_mutex_lock(&p->m);
	p->got = true;
	p->state = host->state;
	pthread_cond_signal(&p->c);
	pthread_mutex_unlock(&p->m);
}

// Ask the console whether it is on, resting, or silent.
static ChiakiDiscoveryHostState console_state(ChiakiLog *log, const char *host, bool ps5, int wait_ms)
{
	struct addrinfo hints = { .ai_socktype = SOCK_DGRAM, .ai_family = strchr(host, ':') ? AF_INET6 : AF_INET }, *ai = NULL;
	if(getaddrinfo(host, NULL, &hints, &ai) || !ai)
		return CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN;
	struct sockaddr_storage addr;
	memcpy(&addr, ai->ai_addr, ai->ai_addrlen);
	socklen_t addr_len = ai->ai_addrlen;
	uint16_t port = htons(ps5 ? CHIAKI_DISCOVERY_PORT_PS5 : CHIAKI_DISCOVERY_PORT_PS4);
	if(addr.ss_family == AF_INET) ((struct sockaddr_in *)&addr)->sin_port = port;
	else ((struct sockaddr_in6 *)&addr)->sin6_port = port;
	sa_family_t family = addr.ss_family;
	freeaddrinfo(ai);

	ChiakiDiscovery discovery;
	if(chiaki_discovery_init(&discovery, log, family) != CHIAKI_ERR_SUCCESS)
		return CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN;
	Probe probe = { PTHREAD_MUTEX_INITIALIZER, PTHREAD_COND_INITIALIZER, false, CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN };
	ChiakiDiscoveryThread thread;
	if(chiaki_discovery_thread_start_oneshot(&thread, &discovery, probe_cb, &probe) != CHIAKI_ERR_SUCCESS)
	{
		chiaki_discovery_fini(&discovery);
		return CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN;
	}
	ChiakiDiscoveryPacket packet = { .cmd = CHIAKI_DISCOVERY_CMD_SRCH,
		.protocol_version = ps5 ? CHIAKI_DISCOVERY_PROTOCOL_VERSION_PS5 : CHIAKI_DISCOVERY_PROTOCOL_VERSION_PS4 };
	chiaki_discovery_send(&discovery, &packet, (struct sockaddr *)&addr, addr_len);
	struct timespec until;
	clock_gettime(CLOCK_REALTIME, &until);
	until.tv_sec += wait_ms / 1000;
	until.tv_nsec += (long)(wait_ms % 1000) * 1000000;
	if(until.tv_nsec >= 1000000000) { until.tv_sec++; until.tv_nsec -= 1000000000; }
	pthread_mutex_lock(&probe.m);
	while(!probe.got && pthread_cond_timedwait(&probe.c, &probe.m, &until) == 0) {}
	ChiakiDiscoveryHostState state = probe.got ? probe.state : CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN;
	pthread_mutex_unlock(&probe.m);
	chiaki_discovery_thread_stop(&thread);
	chiaki_discovery_fini(&discovery);
	return state;
}

// Make sure the console is on. Returns false when it does not come up in time.
static bool wake_console(ChiakiLog *log, const LinkedHost *linked, bool ps5)
{
	char key[17];
	memcpy(key, linked->regist_key, 16);
	key[16] = 0;
	uint64_t credential = strtoull(key, NULL, 16);
	memset(key, 0, sizeof(key));
	int64_t deadline = now_us() + (int64_t)opt.wake_timeout * 1000000;
	bool woke = false;
	int silent = 0;
	while(!want_quit)
	{
		ChiakiDiscoveryHostState state = console_state(log, opt.host, ps5, 1500);
		if(state == CHIAKI_DISCOVERY_HOST_STATE_READY)
		{
			if(woke)
			{
				say("the console is on");
				for(int i = 0; i < 20 && !want_quit; i++) usleep(100000);   // it accepts sessions a moment later
			}
			return true;
		}
		if(state == CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN && ++silent >= 3 && !woke)
		{
			say("no answer from %s (off at the wall, or not this address)", opt.host);
			return false;
		}
		if(now_us() > deadline)
		{
			say("the console did not wake up within %d s", opt.wake_timeout);
			return false;
		}
		if(state == CHIAKI_DISCOVERY_HOST_STATE_STANDBY)
		{
			if(!woke) say("the console rests, waking it");
			pthread_mutex_lock(&lock); phase = "waking"; pthread_mutex_unlock(&lock);
			status_write();
			chiaki_discovery_wakeup(log, NULL, opt.host, credential, ps5);
			woke = true;
			for(int i = 0; i < 20 && !want_quit; i++) usleep(100000);
		}
	}
	return false;
}

static int asked_width = 0, asked_height = 0, asked_kbit = 0;
static int sent_width = 0, sent_height = 0;   // 0 until the console has said what it sends

// What the console really sends (it may answer a request with another size).
static void actual_size(void)
{
	if(!session_running || !session.stream_connection.video_receiver)
		return;
	ChiakiVideoReceiver *vr = session.stream_connection.video_receiver;
	if(vr->profile_cur >= 0 && vr->profile_cur < (int)vr->profiles_count && vr->profiles[vr->profile_cur].width)
	{
		sent_width = opt.width = (int)vr->profiles[vr->profile_cur].width;
		sent_height = opt.height = (int)vr->profiles[vr->profile_cur].height;
	}
}

static void status_write(void)
{
	if(!opt.status_path)
		return;
	static uint64_t last_frames = 0, last_bytes = 0; static int64_t last_t = 0;
	char tmp[512], body[1024];
	pthread_mutex_lock(&lock);
	actual_size();
	int64_t t = now_us();
	double dt = last_t ? (t - last_t) / 1e6 : 0;
	double fps = dt > 0 ? (mux.video_frames - last_frames) / dt : 0;
	double mbit = dt > 0 ? (mux.video_bytes - last_bytes) * 8 / dt / 1e6 : 0;
	last_frames = mux.video_frames; last_bytes = mux.video_bytes; last_t = t;
	double rtt_ms = session_running ? session.rtt_us / 1000.0 : 0;
	snprintf(body, sizeof(body),
		"{\"phase\": \"%s\", \"ended\": %s, \"error\": %s, \"reason\": \"%s\", \"rtt_ms\": %.2f, \"fps\": %.1f, \"mbit\": %.2f, "
		"\"frames\": %llu, \"keyframes\": %llu, \"frames_lost\": %llu, \"audio_packets\": %llu, \"controllers\": %d, "
		"\"codec\": \"%s\", \"width\": %d, \"height\": %d, \"since_last_frame_ms\": %.0f, \"login_pin_wanted\": %s, "
		"\"audio\": \"%s\", \"audio_dropped\": %llu, \"first_frame_monotonic\": %.6f, \"login_pin_wrong\": %s, "
		"\"asked_width\": %d, \"asked_height\": %d, \"asked_mbit\": %.1f, \"asked_fps\": %d}\n",
		session_ended ? "ended" : phase, session_ended ? "true" : "false", end_is_error ? "true" : "false", end_reason, rtt_ms, fps, mbit,
		(unsigned long long)mux.video_frames, (unsigned long long)mux.keyframes, (unsigned long long)mux.frames_lost,
		(unsigned long long)mux.audio_packets, pad_count,
		opt.codec == CHIAKI_CODEC_H264 ? "h264" : opt.codec == CHIAKI_CODEC_H265 ? "hevc" : "hevc-hdr",
		opt.selftest_video ? opt.width : sent_width, opt.selftest_video ? opt.height : sent_height,
		mux.last_video_us ? (t - mux.last_video_us) / 1000.0 : -1.0, pin_requested ? "true" : "false",
		player.fd >= 0 ? "play" : mux.audio ? "mux" : "off", (unsigned long long)player.dropped, mux.first_video_us / 1e6,
		pin_wrong ? "true" : "false", asked_width, asked_height, asked_kbit / 1000.0, opt.fps);
	pthread_mutex_unlock(&lock);
	snprintf(tmp, sizeof(tmp), "%s.tmp", opt.status_path);
	FILE *f = fopen(tmp, "w");
	if(!f)
		return;
	fputs(body, f);
	fclose(f);
	rename(tmp, opt.status_path);
}

// Lines on stdin: "quit", "pin DIGITS", "sleep" (put the console to rest and quit), "home".
// When stdin is a pipe or socket, its end (the starter closed it or died) also ends the session.
static void *stdin_thread(void *user)
{
	(void)user;
	struct stat st;
	bool eof_quits = fstat(STDIN_FILENO, &st) == 0 && (S_ISFIFO(st.st_mode) || S_ISSOCK(st.st_mode));
	// read(), not stdio: a thread waiting inside fgets would hold up exit()
	char line[128];
	for(;;)
	{
		size_t n = 0;
		char c = 0;
		ssize_t r;
		while((r = read(STDIN_FILENO, &c, 1)) == 1 && c != '\n')
			if(n < sizeof(line) - 1) line[n++] = c;
		line[n] = 0;
		if(r != 1 && !n)
			break;
		line[strcspn(line, "\r\n")] = 0;
		if(!strcmp(line, "quit")) { want_quit = 1; return NULL; }
		pthread_mutex_lock(&lock);
		bool ok = session_running;
		pthread_mutex_unlock(&lock);
		if(ok && !strncmp(line, "pin ", 4))
		{
			pthread_mutex_lock(&lock); pin_requested = pin_wrong = false; phase = "connecting"; pthread_mutex_unlock(&lock);
			chiaki_session_set_login_pin(&session, (const uint8_t *)line + 4, strlen(line + 4));
		}
		else if(ok && !strcmp(line, "sleep")) { chiaki_session_goto_bed(&session); want_quit = 1; memset(line, 0, sizeof(line)); return NULL; }
		else if(ok && !strcmp(line, "home")) chiaki_session_go_home(&session);
		memset(line, 0, sizeof(line));
		if(r != 1)
			break;
	}
	if(eof_quits)
		want_quit = 1;
	return NULL;
}

// Ends the program in every phase: when the player closed our stdout (nothing is written while
// waking or waiting for the passcode, so a write would never notice), and, as a last resort, when
// an orderly stop takes longer than three seconds.
static void *watch_thread(void *user)
{
	(void)user;
	int64_t quit_since = 0;
	for(;;)
	{
		struct pollfd out = { .fd = STDOUT_FILENO, .events = 0 };
		if(poll(&out, 1, 100) > 0 && (out.revents & (POLLERR | POLLHUP | POLLNVAL)))
		{
			if(!want_quit) set_end("the player closed the stream", false);
			want_quit = 1;
		}
		if(want_quit)
		{
			if(!quit_since) quit_since = now_us();
			else if(now_us() - quit_since > 3000000)
			{
				if(player.pid > 0) kill(player.pid, SIGTERM);
				_exit(exit_code_hint);
			}
		}
	}
	return NULL;
}

// --selftest-video FILE.h265 [--selftest-audio FILE.ogg]: no console; the files are played into
// the same callbacks at their own pace, so the stream side can be tested with any player.
static void *selftest_thread(void *user)
{
	(void)user;
	AVFormatContext *v = NULL, *a = NULL;
	if(avformat_open_input(&v, opt.selftest_video, NULL, NULL) < 0 || avformat_find_stream_info(v, NULL) < 0)
	{
		set_end("selftest: cannot read the video file", true);
		return NULL;
	}
	if(opt.selftest_audio && strcmp(opt.audio_mode, "off") && avformat_open_input(&a, opt.selftest_audio, NULL, NULL) >= 0 && avformat_find_stream_info(a, NULL) >= 0)
	{
		ChiakiAudioHeader h = { .channels = (uint8_t)a->streams[0]->codecpar->ch_layout.nb_channels, .bits = 16, .rate = 48000, .frame_size = 480 };
		audio_header_cb(&h, NULL);
	}
	else
		a = NULL;
	pthread_mutex_lock(&lock); session_connected = true; phase = "streaming"; pthread_mutex_unlock(&lock);
	AVPacket *vp = av_packet_alloc(), *ap = av_packet_alloc();
	int64_t start = now_us(), frame = 0, apkt = 0;
	bool have_a = a && av_read_frame(a, ap) >= 0;
	while(!want_quit && av_read_frame(v, vp) >= 0)
	{
		int64_t due = start + frame * 1000000 / opt.fps;
		while(have_a && start + apkt * 10000 <= due)
		{
			int64_t adue = start + apkt * 10000, w = adue - now_us();
			if(w > 0) usleep((useconds_t)w);
			audio_frame_cb(ap->data, (size_t)ap->size, NULL);
			av_packet_unref(ap);
			apkt++;
			have_a = av_read_frame(a, ap) >= 0;
		}
		int64_t w = due - now_us();
		if(w > 0) usleep((useconds_t)w);
		video_cb(vp->data, (size_t)vp->size, 0, false, NULL);
		av_packet_unref(vp);
		frame++;
	}
	set_end("selftest: end of file", false);
	return NULL;
}

static void on_signal(int sig) { (void)sig; want_quit = 1; }

static void usage(void)
{
	fputs("usage: console-remote-ps --host ADDRESS [options] > stream\n"
		"  --nickname NAME      which linked console of Chiaki.conf (default: the first)\n"
		"  --conf FILE          default ~/.config/Chiaki/Chiaki.conf\n"
		"  --resolution N       1080 (default), 720, 540, 360; 1440 and 2160 are asked for as given\n"
		"                       (libchiaki sends any size; the status file shows what the console sends)\n"
		"  --fps N              60 (default) or 30\n"
		"  --codec NAME         hevc (default on a PS5), h264, hevc-hdr\n"
		"  --bitrate MBIT       2 to 100; default 15 at 1080p (10, 6, 2 below), 30 above 1080p\n"
		"  --format NAME        nut (default), matroska or mpegts\n"
		"  --status FILE        a line of JSON about the session, rewritten every second\n"
		"  --passcode-file FILE the console user's login passcode (a file only you can read; read once,\n"
		"                       never logged). Without it the status says login_pin and stdin takes \"pin DIGITS\"\n"
		"  --probe              only print whether the console is on, rest or silent\n"
		"  --audio MODE         play (default: sound through pacat as \"Console\", the stream is video only),\n"
		"                       mux (Opus inside the stream, for the player to play) or off\n"
		"  --no-audio  --no-controllers  --no-motion  --no-wake  --wake-timeout S  --sleep-on-exit  --verbose\n"
		"stdin takes the lines: quit, pin DIGITS, sleep, home\n", stderr);
}

int main(int argc, char **argv)
{
	static const struct option longopts[] = {
		{ "host", 1, 0, 'h' }, { "nickname", 1, 0, 'n' }, { "conf", 1, 0, 'c' }, { "resolution", 1, 0, 'r' }, { "fps", 1, 0, 'f' },
		{ "codec", 1, 0, 'C' }, { "bitrate", 1, 0, 'b' }, { "format", 1, 0, 'F' }, { "status", 1, 0, 's' }, { "passcode-file", 1, 0, 'p' },
		{ "no-audio", 0, 0, 1 }, { "no-controllers", 0, 0, 2 }, { "verbose", 0, 0, 3 }, { "sleep-on-exit", 0, 0, 4 }, { "no-wake", 0, 0, 5 },
		{ "wake-timeout", 1, 0, 6 }, { "no-motion", 0, 0, 7 }, { "help", 0, 0, 8 }, { "probe", 0, 0, 9 }, { "selftest-video", 1, 0, 10 }, { "selftest-audio", 1, 0, 11 }, { "audio", 1, 0, 12 }, { "selftest-hold", 1, 0, 13 }, { 0, 0, 0, 0 } };
	bool codec_given = false;
	for(int c; (c = getopt_long(argc, argv, "", longopts, NULL)) != -1; )
	{
		switch(c)
		{
			case 'h': opt.host = optarg; break;
			case 'n': opt.nickname = optarg; break;
			case 'c': opt.conf = optarg; break;
			case 'r': opt.height = atoi(optarg); break;
			case 'f': opt.fps = atoi(optarg); break;
			case 'C': codec_given = true;
				opt.codec = !strcmp(optarg, "h264") ? CHIAKI_CODEC_H264 : !strcmp(optarg, "hevc-hdr") ? CHIAKI_CODEC_H265_HDR : CHIAKI_CODEC_H265; break;
			case 'b': opt.bitrate = atoi(optarg); break;
			case 'F': opt.format = optarg; break;
			case 's': opt.status_path = optarg; break;
			case 'p': opt.passcode_file = optarg; break;
			case 1: opt.no_audio = true; opt.audio_mode = "off"; break;
			case 12: opt.audio_mode = optarg; opt.no_audio = !strcmp(optarg, "off"); break;
			case 2: opt.no_pads = true; break;
			case 3: opt.verbose = true; break;
			case 4: opt.sleep_on_exit = true; break;
			case 5: opt.no_wake = true; break;
			case 6: opt.wake_timeout = atoi(optarg); break;
			case 7: opt.motion = false; break;
			case 9: opt.probe = true; break;
			case 10: opt.selftest_video = optarg; opt.host = "selftest"; break;
			case 11: opt.selftest_audio = optarg; break;
			case 13: opt.selftest_hold = optarg; opt.host = "selftest"; break;
			default: usage(); return EXIT_USAGE;
		}
	}
	if(opt.host && opt.probe)
	{
		// only ask: prints on, rest or silent (no key needed, nothing is changed)
		ChiakiLog plog;
		chiaki_log_init(&plog, 0, log_cb, NULL);
		chiaki_lib_init();
		ChiakiDiscoveryHostState st = console_state(&plog, opt.host, true, 1500);
		if(st == CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN)
			st = console_state(&plog, opt.host, false, 1500);
		puts(st == CHIAKI_DISCOVERY_HOST_STATE_READY ? "on" : st == CHIAKI_DISCOVERY_HOST_STATE_STANDBY ? "rest" : "silent");
		return st == CHIAKI_DISCOVERY_HOST_STATE_UNKNOWN ? EXIT_UNREACHABLE : EXIT_OK;
	}
	if(!opt.host || isatty(STDOUT_FILENO))
	{
		if(opt.host) say("stdout is a terminal; pipe it into a player");
		usage();
		return EXIT_USAGE;
	}
	if(strcmp(opt.format, "nut") && strcmp(opt.format, "matroska") && strcmp(opt.format, "mpegts"))
	{
		usage();
		return EXIT_USAGE;
	}
	if(opt.bitrate && (opt.bitrate < 2 || opt.bitrate > 100))
	{
		say("--bitrate is in Mbit per second, 2 to 100");
		return EXIT_USAGE;
	}
	if(opt.height != 360 && opt.height != 540 && opt.height != 720 && opt.height != 1080 && opt.height != 1440 && opt.height != 2160)
	{
		say("--resolution is 360, 540, 720, 1080, 1440 or 2160");
		return EXIT_USAGE;
	}
	int want_height = opt.height;
	ChiakiVideoResolutionPreset preset = opt.height >= 1080 ? CHIAKI_VIDEO_RESOLUTION_PRESET_1080p : opt.height >= 720 ? CHIAKI_VIDEO_RESOLUTION_PRESET_720p
		: opt.height >= 540 ? CHIAKI_VIDEO_RESOLUTION_PRESET_540p : CHIAKI_VIDEO_RESOLUTION_PRESET_360p;

	char conf_default[512];
	if(!opt.conf)
	{
		const char *xdg = getenv("XDG_CONFIG_HOME"), *home = getenv("HOME");
		if(xdg && *xdg) snprintf(conf_default, sizeof(conf_default), "%s/Chiaki/Chiaki.conf", xdg);
		else snprintf(conf_default, sizeof(conf_default), "%s/.config/Chiaki/Chiaki.conf", home ? home : ".");
		opt.conf = conf_default;
	}
	LinkedHost linked;
	memset(&linked, 0, sizeof(linked));
	if(opt.selftest_hold)
	{
		// stays in one phase without a console, to test that the program ends from there
		signal(SIGPIPE, SIG_IGN);
		struct sigaction hsa = { .sa_handler = on_signal };
		sigaction(SIGTERM, &hsa, NULL);
		sigaction(SIGINT, &hsa, NULL);
		pthread_t w, in;
		pthread_create(&w, NULL, watch_thread, NULL);
		if(!isatty(STDIN_FILENO)) pthread_create(&in, NULL, stdin_thread, NULL);
		pthread_mutex_lock(&lock);
		phase = !strcmp(opt.selftest_hold, "waking") ? "waking" : "login_pin";
		pin_requested = !strcmp(phase, "login_pin");
		pthread_mutex_unlock(&lock);
		while(!want_quit) { status_write(); usleep(100000); }
		pthread_mutex_lock(&lock);
		if(!session_ended) { session_ended = true; snprintf(end_reason, sizeof(end_reason), "stopped"); }
		pthread_mutex_unlock(&lock);
		status_write();
		fflush(stderr);
		_exit(pin_requested ? EXIT_PIN : EXIT_OK);
	}
	if(opt.selftest_video)
	{
		pthread_t w;
		pthread_create(&w, NULL, watch_thread, NULL);
		signal(SIGPIPE, SIG_IGN);
		struct sigaction tsa = { .sa_handler = on_signal };
		sigaction(SIGTERM, &tsa, NULL);
		sigaction(SIGINT, &tsa, NULL);
		fcntl(STDOUT_FILENO, F_SETPIPE_SZ, 1 << 20);
		av_log_set_level(AV_LOG_ERROR);
		opt.width = 1920; opt.height = 1080;
		pthread_t t;
		pthread_create(&t, NULL, selftest_thread, NULL);
		int64_t last = 0;
		while(!want_quit)
		{
			pthread_mutex_lock(&lock); bool ended = session_ended; pthread_mutex_unlock(&lock);
			if(ended) break;
			usleep(20000);
			if(now_us() - last > 1000000) { last = now_us(); status_write(); }
		}
		want_quit = 1;
		pthread_join(t, NULL);
		pthread_mutex_lock(&lock);
		if(mux.header_written && !mux.failed) av_write_trailer(mux.ctx);
		player_stop();
		pthread_mutex_unlock(&lock);
		status_write();
		return EXIT_OK;
	}
	if(!load_linked_host(opt.conf, opt.nickname, &linked))
	{
		say("no linked console%s%s in %s; link it first", opt.nickname ? " named " : "", opt.nickname ? opt.nickname : "", opt.conf);
		pthread_mutex_lock(&lock); phase = "not_linked"; pthread_mutex_unlock(&lock);
		set_end("not linked", true);
		status_write();
		return EXIT_NOT_LINKED;
	}
	bool ps5 = linked.target >= 1000000;
	if(!ps5 && !codec_given)
		opt.codec = CHIAKI_CODEC_H264;

	signal(SIGPIPE, SIG_IGN);
	struct sigaction sa = { .sa_handler = on_signal };
	sigaction(SIGTERM, &sa, NULL);
	sigaction(SIGINT, &sa, NULL);
	sigaction(SIGHUP, &sa, NULL);
	fcntl(STDOUT_FILENO, F_SETPIPE_SZ, 1 << 20);
	pthread_t watcher, in_thread;
	pthread_create(&watcher, NULL, watch_thread, NULL);
	pthread_detach(watcher);
	if(!isatty(STDIN_FILENO) && pthread_create(&in_thread, NULL, stdin_thread, NULL) == 0)
		pthread_detach(in_thread);

	if(opt.passcode_file)
	{
		struct stat st;
		FILE *pf = fopen(opt.passcode_file, "r");
		if(!pf || fstat(fileno(pf), &st) < 0)
			say("cannot read the passcode file");
		else if(st.st_mode & 077)
			say("the passcode file can be read by others (chmod 600 it); not using it");
		else if(fgets(passcode, sizeof(passcode), pf))
		{
			passcode[strcspn(passcode, "\r\n \t")] = 0;
			for(char *c = passcode; *c; c++)
				if(!isdigit((unsigned char)*c)) { memset(passcode, 0, sizeof(passcode)); say("the passcode file does not hold digits; not using it"); break; }
		}
		if(pf) fclose(pf);
	}

	ChiakiLog log;
	chiaki_log_init(&log, opt.verbose ? (CHIAKI_LOG_ALL & ~CHIAKI_LOG_VERBOSE) : (CHIAKI_LOG_ERROR | CHIAKI_LOG_WARNING), log_cb, NULL);
	if(chiaki_lib_init() != CHIAKI_ERR_SUCCESS)
	{
		say("libchiaki did not start");
		return EXIT_SESSION;
	}
	av_log_set_level(AV_LOG_ERROR);

	if(!opt.no_pads)
	{
		SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI_PS4_RUMBLE, "1");
		SDL_SetHint(SDL_HINT_JOYSTICK_HIDAPI_PS5_RUMBLE, "1");
		SDL_SetHint(SDL_HINT_JOYSTICK_ALLOW_BACKGROUND_EVENTS, "1");
		SDL_SetHint(SDL_HINT_NO_SIGNAL_HANDLERS, "1");
		if(SDL_Init(SDL_INIT_GAMECONTROLLER | SDL_INIT_EVENTS) < 0)
		{
			say("controllers are off: %s", SDL_GetError());
			opt.no_pads = true;
		}
	}

	say("%s %s at %s, %dp%d %s", ps5 ? "PS5" : "PS4", linked.nickname, opt.host, opt.height, opt.fps,
		opt.codec == CHIAKI_CODEC_H264 ? "H.264" : opt.codec == CHIAKI_CODEC_H265 ? "H.265" : "H.265 HDR");
	pthread_mutex_lock(&lock); phase = "finding"; pthread_mutex_unlock(&lock);
	status_write();
	if(!opt.no_wake && !wake_console(&log, &linked, ps5))
	{
		memset(&linked, 0, sizeof(linked));
		if(want_quit)
			return EXIT_OK;
		set_end("the console does not answer", true);
		status_write();
		return EXIT_UNREACHABLE;
	}

	ChiakiConnectInfo info;
	memset(&info, 0, sizeof(info));
	info.ps5 = ps5;
	info.host = opt.host;
	memcpy(info.regist_key, linked.regist_key, sizeof(info.regist_key));
	memcpy(info.morning, linked.rp_key, sizeof(info.morning));
	memset(&linked, 0, sizeof(linked));
	chiaki_connect_video_profile_preset(&info.video_profile, preset, opt.fps >= 60 ? CHIAKI_VIDEO_FPS_PRESET_60 : CHIAKI_VIDEO_FPS_PRESET_30);
	info.video_profile.codec = opt.codec;
	if(want_height > 1080)
	{
		// beyond libchiaki's presets: the request carries any size, the console decides
		info.video_profile.width = want_height == 1440 ? 2560 : 3840;
		info.video_profile.height = (unsigned)want_height;
		info.video_profile.bitrate = 30000;
	}
	if(opt.bitrate > 0)
		info.video_profile.bitrate = (unsigned)opt.bitrate * 1000;
	asked_width = (int)info.video_profile.width;
	asked_height = (int)info.video_profile.height;
	asked_kbit = (int)info.video_profile.bitrate;
	opt.width = (int)info.video_profile.width;
	opt.height = (int)info.video_profile.height;
	opt.fps = (int)info.video_profile.max_fps;
	info.video_profile_auto_downgrade = true;
	info.enable_keyboard = false;
	info.enable_dualsense = false;
	info.enable_idr_on_fec_failure = true;
	info.packet_loss_max = 0.05;

	pthread_mutex_lock(&lock); phase = "connecting"; pthread_mutex_unlock(&lock);
	status_write();
	ChiakiErrorCode err = chiaki_session_init(&session, &info, &log);
	memset(&info, 0, sizeof(info));
	if(err != CHIAKI_ERR_SUCCESS)
	{
		say("session init failed: %s", chiaki_error_string(err));
		set_end("session init failed", true);
		status_write();
		return EXIT_SESSION;
	}
	chiaki_session_set_event_cb(&session, event_cb, NULL);
	chiaki_session_set_video_sample_cb(&session, video_cb, NULL);
	if(strcmp(opt.audio_mode, "off"))
	{
		ChiakiAudioSink sink = { .user = NULL, .header_cb = audio_header_cb, .frame_cb = audio_frame_cb };
		chiaki_session_set_audio_sink(&session, &sink);
	}
	err = chiaki_session_start(&session);
	if(err != CHIAKI_ERR_SUCCESS)
	{
		say("session start failed: %s", chiaki_error_string(err));
		chiaki_session_fini(&session);
		set_end("session start failed", true);
		status_write();
		return EXIT_SESSION;
	}
	pthread_mutex_lock(&lock); session_running = true; pthread_mutex_unlock(&lock);

	int64_t last_status = 0;
	int last_rumble_l = -1, last_rumble_r = -1;
	while(!want_quit)
	{
		pthread_mutex_lock(&lock);
		bool ended = session_ended;
		pthread_mutex_unlock(&lock);
		if(ended)
			break;
		if(!opt.no_pads)
		{
			SDL_Event e;
			bool changed = false;
			if(SDL_WaitEventTimeout(&e, 4))
			{
				do changed |= pad_event(&e); while(SDL_PollEvent(&e));
			}
			if(changed)
				pads_send();
			int l = rumble_left, r = rumble_right;
			if(l != last_rumble_l || r != last_rumble_r)
			{
				last_rumble_l = l; last_rumble_r = r;
				for(int i = 0; i < MAX_PADS; i++)
					if(pads[i].pad)
						SDL_GameControllerRumble(pads[i].pad, (Uint16)(l << 8), (Uint16)(r << 8), 5000);
			}
		}
		else
			usleep(20000);
		int64_t t = now_us();
		if(t - last_status > 1000000)
		{
			last_status = t;
			status_write();
		}
	}

	exit_code_hint = pin_requested ? EXIT_PIN : (session_ended && end_is_error) ? EXIT_SESSION : EXIT_OK;
	status_write();
	say("stopping");
	if(opt.sleep_on_exit && session_connected)
	{
		chiaki_session_goto_bed(&session);
		usleep(300000);
	}
	chiaki_session_stop(&session);
	chiaki_session_join(&session);
	pthread_mutex_lock(&lock);
	session_running = false;
	if(mux.header_written && !mux.failed)
		av_write_trailer(mux.ctx);
	bool error = session_ended && end_is_error;
	bool wanted_pin = pin_requested;
	if(!session_ended) { session_ended = true; snprintf(end_reason, sizeof(end_reason), "stopped"); }
	player_stop();
	pthread_mutex_unlock(&lock);
	chiaki_session_fini(&session);
	status_write();
	if(!opt.no_pads)
		SDL_Quit();
	fflush(stderr);
	_exit(wanted_pin ? EXIT_PIN : error ? EXIT_SESSION : EXIT_OK);
}
