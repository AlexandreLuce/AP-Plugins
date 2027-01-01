/*
 * Les trois moteurs à séquenceur, pilotés par tests/test_synchro.py : mêmes blocs, même heure, mêmes trames. Rien que leurs positions.
 *
 *     gcc -O2 -fno-math-errno -shared -fPIC -o synchro.so tests/synchro.c -lm
 */
#define TB3_NO_FILE
#define TR8_NO_FILE
#define SMP_NO_FILE
#include "../plugins/bass33/bass33.h"
#include "../plugins/beat88/beat88.h"
#include "../plugins/sampler/sampler.h"

#ifdef _WIN32
#define API __declspec(dllexport)
#else
#define API __attribute__((visibility("default")))
#endif

static tb3_t B;
static tr8_t R;
static smp_t P;
static double out[8192];

API void sy_init(double fs) { tb3_init(&B, fs); tr8_init(&R, fs); smp_init(&P, fs); }

API int sy_song(const void *d, int n)
{
    if (n != (int)sizeof(smp_songf_t))
        return 0;
    memcpy(&P.song[P.w_song].f, d, sizeof(smp_songf_t));
    return smp_song_ready(&P);
}

/* Une période de n trames, dont la première est entendue à now ; a, b, c : blocs lus, ou NULL s'ils n'ont pas changé.
 * pos : position, début du motif et motif de chacun, avant ces trames ; position -1 : arrêté. */
API void sy_period(const void *a, const void *b, const void *c, int64_t now, int n, double *pos)
{
    const tb3_msg_t was = B.m;
    const int had = B.have;
    if (a) {
        tb3_take(&B, (const tb3_msg_t *)a);
        B.live = B.have;
    }
    tb3_sync(&B, had ? &was : NULL, now);
    if (b) {
        tr8_take(&R, (const tr8_msg_t *)b, now);
        R.live = R.have;
    }
    tr8_period(&R, now);
    if (c) {
        smp_take(&P, (const smp_msg_t *)c, now);
        P.live = P.have;
    }
    smp_period(&P, now);
    tb3_render(&B, out, n);
    tr8_render(&R, out, n);
    smp_render(&P, out, n);
    pos[0] = B.at_pos; pos[1] = (double)B.first; pos[2] = B.pat;
    pos[3] = R.pos;    pos[4] = R.pat0;          pos[5] = R.pat;
    pos[6] = P.pos;    pos[7] = P.pat0;          pos[8] = P.pat;
}
