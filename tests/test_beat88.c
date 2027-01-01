/*
 * Essais de plugins/beat88/beat88.h, sans moteur ni carte son :
 *
 *     gcc -O2 -Wall -Wextra -o /tmp/test_beat88 tests/test_beat88.c -lm && /tmp/test_beat88 [DOSSIER]
 *
 * DOSSIER : y écrit aussi chaque son et un rythme en WAV, à écouter. Lecture du fichier du plugin essayée sous Linux seulement.
 */
#ifdef _WIN32
#define TR8_NO_FILE
#endif
#define _GNU_SOURCE
#include "../plugins/beat88/beat88.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static int bad, count;
#define CHECK(ok, ...) do { count++; if (!(ok)) { bad++; printf("ÉCHEC l.%d : ", __LINE__); printf(__VA_ARGS__); puts(""); } } while (0)
#define SEC 1000000000LL
#define LONG 20                     /* s : le plus long rendu */

static const char *const NAME[TR8_SOUNDS] = { "grosse-caisse", "caisse-claire", "tom-grave", "tom-medium", "tom-aigu", "rimshot", "clap", "cloche",
                                              "cymbale", "charleston-ouvert", "charleston-ferme", "conga-grave", "conga-medium", "conga-aigu", "claves", "maracas" };
static tr8_t S;
static double *buf;
static uint32_t seq;
static int64_t T;                   /* horloge de l'essai, ns */

static tr8_msg_t base(void)
{
    static const float P[T8P_N] = { -12, 60, 50, 100, 40, 50, 100, 50, 60, 100, 50, 100, 50, 100, 50, 100, 100, 100, 100, 50, 50, 100, 50, 100, 0, 0, 0, 0, 0 };
    tr8_msg_t m;
    memset(&m, 0, sizeof m);
    m.magic = TR8_MAGIC;
    m.bar = 16; m.parts = 1; m.div = 4; m.tempo = 120;
    memcpy(m.p, P, sizeof P);
    return m;
}

static int put(tr8_msg_t *m)
{
    m->seq = ++seq;
    m->beat = T;
    m->crc = tr8_crc(m, offsetof(tr8_msg_t, crc));
    return tr8_take(&S, m, T);
}

static void begin(double fs, tr8_msg_t *m)
{
    tr8_init(&S, fs);
    T = 1000 * SEC;
    put(m);
}

static void strike(tr8_msg_t *m, int k, float v) { m->trig[k]++; m->vel[k] = v; put(m); }

/* Rend n trames par périodes de per ; l'horloge suit. Renvoie le nombre de périodes sonores. */
static int run(double *out, long n, int per)
{
    long i;
    int on = 0;
    for (i = 0; i < n; i += per) {
        const int len = n - i < per ? (int)(n - i) : per;
        tr8_period(&S, T);
        if (tr8_render(&S, out + i, len))
            on++;
        else
            memset(out + i, 0, (size_t)len * sizeof *out);
        T += llround(len * 1e9 / S.fs);
    }
    return on;
}

static double peak(const double *b, long n)
{
    double p = 0;
    long i;
    for (i = 0; i < n; i++) p = fmax(p, fabs(b[i]));
    return p;
}

static double power(const double *b, long n, double f, double fs)        /* énergie à cette fréquence */
{
    const double c = cos(2 * M_PI * f / fs), s = sin(2 * M_PI * f / fs);
    double re = 0, im = 0, x = 1, y = 0, t;
    long i;
    for (i = 0; i < n; i++) { re += b[i] * x; im += b[i] * y; t = x * c - y * s; y = x * s + y * c; x = t; }
    return sqrt(re * re + im * im) / n;
}

static double loudest(const double *b, long n, double lo, double hi, double fs)
{
    double f, best = 0, at = 0;
    for (f = lo; f < hi; f *= 1.01) { const double p = power(b, n, f, fs); if (p > best) { best = p; at = f; } }
    return at;
}

static double lasts(const double *b, long n, double db, double fs)       /* s jusqu'à db sous la crête */
{
    const double lim = peak(b, n) * pow(10, db / 20);
    while (n > 0 && fabs(b[n - 1]) < lim) n--;
    return n / fs;
}

/* Départs de grosse caisse : premières trames non nulles après un silence d'au moins gap trames. */
static int starts(const double *b, long n, long *at, int max, long gap)
{
    long i, quiet = gap;
    int c = 0;
    for (i = 0; i < n; i++) {
        if (b[i] != 0.0) { if (quiet >= gap && c < max) at[c++] = i; quiet = 0; }
        else quiet++;
    }
    return c;
}

static void wav(const char *dir, const char *name, const double *b, long n, double fs)
{
    char path[512];
    FILE *f;
    long i;
    uint32_t h[11] = { 0x46464952u, (uint32_t)(36 + 2 * n), 0x45564157u, 0x20746D66u, 16, 0x00010001u, (uint32_t)fs, (uint32_t)(2 * fs), 0x00100002u, 0x61746164u, (uint32_t)(2 * n) };
    snprintf(path, sizeof path, "%s/%s.wav", dir, name);
    if (!(f = fopen(path, "wb"))) return;
    fwrite(h, 4, 11, f);
    for (i = 0; i < n; i++) { const int16_t v = (int16_t)lrint(32767 * tr8_clamp(b[i], -1, 1)); fwrite(&v, 2, 1, f); }
    fclose(f);
}

static void sounds(double fs, const char *dir)
{
    static const double HZ[TR8_SOUNDS][2] = { { 45, 60 }, { 165, 350 }, { 80, 110 }, { 118, 160 }, { 165, 225 }, { 430, 1750 }, { 800, 1350 }, { 500, 2800 }, { 2500, 12000 },
                                              { 5500, 14000 }, { 5500, 14000 }, { 165, 215 }, { 250, 310 }, { 370, 450 }, { 2400, 2600 }, { 4500, 21000 } };
    const long n = (long)(4 * fs);
    int k;
    for (k = 0; k < TR8_SOUNDS; k++) {
        tr8_msg_t m = base();
        double p, d, f, jump = 0;
        long i;
        begin(fs, &m);
        CHECK(run(buf, 1024, 128) == 0 && !S.act, "au repos : rien n'est calculé");
        strike(&m, k, 1);
        run(buf, n, 128);
        p = peak(buf, n) / pow(10, -12 / 20.0);
        d = lasts(buf, n, -40, fs);
        f = loudest(buf, (long)(0.15 * fs), 40, fmin(20000, fs * .45), fs);
        if (dir) { printf("%-18s crête %.2f  -40 dB en %.0f ms  %.0f Hz\n", NAME[k], p, d * 1000, f); wav(dir, NAME[k], buf, (long)(1.5 * fs), fs); }
        CHECK(p > 0.4 && p < 1.35, "%s à %.0f Hz : crête %.2f", NAME[k], fs, p);
        CHECK(d > 0.01 && d < 2.5, "%s : %.3f s", NAME[k], d);
        CHECK(f > HZ[k][0] && f < HZ[k][1], "%s à %.0f Hz : %.0f Hz", NAME[k], fs, f);
        CHECK(!S.act && run(buf, 1024, 128) == 0, "%s : éteint, plus rien n'est calculé", NAME[k]);
        /* refrappé pendant qu'il sonne : pas de saut plus grand que ceux du son lui-même */
        begin(fs, &m);
        strike(&m, k, 1);
        run(buf, (long)(.03 * fs), 128);
        for (i = 1; i < (long)(.03 * fs); i++) jump = fmax(jump, fabs(buf[i] - buf[i - 1]));
        d = buf[(long)(.03 * fs) - 1];
        strike(&m, k, 1);
        run(buf, 64, 64);
        CHECK(fabs(buf[0] - d) <= 1.3 * jump + .01, "%s refrappé : saut de %.3f (%.3f)", NAME[k], fabs(buf[0] - d), jump);
    }
}

static void knobs(void)
{
    const double fs = 48000;
    tr8_msg_t m = base();
    double a, b;
    m.p[T8P_BDD] = 0; begin(fs, &m); strike(&m, TR8_BD, 1); run(buf, 192000, 128); a = lasts(buf, 192000, -40, fs);
    m.p[T8P_BDD] = 100; begin(fs, &m); strike(&m, TR8_BD, 1); run(buf, 192000, 128); b = lasts(buf, 192000, -40, fs);
    CHECK(a < .25 && b > 1.2, "déclin de la grosse caisse : %.2f à %.2f s", a, b);
    m = base(); m.p[T8P_OHD] = 100; begin(fs, &m); strike(&m, TR8_OH, 1); run(buf, 4800, 128); strike(&m, TR8_CH, 1);
    m.p[T8P_CHL] = 0; put(&m); run(buf, 48000, 128);
    CHECK(lasts(buf, 48000, -40, fs) < .12, "charleston fermé : il étouffe l'ouvert, %.3f s", lasts(buf, 48000, -40, fs));
    m = base(); m.p[T8P_LEVEL] = -30; begin(fs, &m); strike(&m, TR8_BD, 1); run(buf, 9600, 128); a = peak(buf, 9600);
    m = base(); begin(fs, &m); strike(&m, TR8_BD, 1); run(buf, 9600, 128); b = peak(buf, 9600);
    CHECK(fabs(20 * log10(b / a) - 18) < .2, "niveau général : %.1f dB d'écart", 20 * log10(b / a));
    m = base(); begin(fs, &m); strike(&m, TR8_BD, .3f); run(buf, 9600, 128);
    CHECK(peak(buf, 9600) < .5 * b, "force de frappe");
    m = base(); m.p[T8P_LEVEL] = -3; begin(fs, &m);
    for (int k = 0; k < TR8_SOUNDS; k++) { m.trig[k]++; m.vel[k] = 1; }
    put(&m); run(buf, 48000, 128);
    CHECK(peak(buf, 48000) <= 1.0, "tout à la fois, au maximum : %.3f", peak(buf, 48000));
}

static void sequencer(double fs)
{
    const double st = fs * 60 / 120 / 4;             /* trames d'un pas */
    tr8_msg_t m = base();
    long at[64], i;
    int n, k;
    double worst = 0;
    static double other[48000 * 4];
    m.p[T8P_BDD] = 0;
    m.mask[TR8_CH] = 0xFFFF; m.mask[TR8_CH] = 0; m.mask[TR8_RS] = 0x1111; m.pat = 1;
    begin(fs, &m);
    m.run = 1; m.start = T + SEC / 25; put(&m);
    run(buf, (long)(4 * fs), 128);
    n = starts(buf, (long)(4 * fs), at, 64, (long)(.05 * fs));
    CHECK(n == 8, "quatre temps par mesure, deux mesures : %d", n);
    for (k = 0; k < n; k++) worst = fmax(worst, fabs(at[k] - (fs * .04 + k * 4 * st)));
    CHECK(worst <= 2, "pas à leur place à la trame près : %.1f", worst);

    /* mêmes départs quelle que soit la période */
    m.run = 0; begin(fs, &m); m.run = 1; m.start = T + SEC / 25; put(&m);
    if (fs == 48000) { run(other, 48000 * 4, 441); for (i = 0; i < 48000 * 4 && other[i] == buf[i]; i++) { } CHECK(i > 1900, "identique jusqu'à %ld", i);
        CHECK(starts(other, 48000 * 4, at, 64, 2400) == 8 && labs(at[7] - (long)(fs * .04 + 28 * st)) <= 2, "périodes de 441 : mêmes instants"); }

    /* balancement : seuls les pas impairs reculent */
    m = base(); m.mask[TR8_RS] = 3; m.p[T8P_SWING] = 66; m.pat = 1;
    begin(fs, &m); m.run = 1; m.start = T + SEC / 25; put(&m); run(buf, (long)fs, 128);
    n = starts(buf, (long)fs, at, 64, (long)(.05 * fs));
    CHECK(n == 2 && fabs(at[1] - at[0] - 1.32 * st) <= 2, "balancement 66 %% : %.2f pas", n == 2 ? (at[1] - at[0]) / st : 0);

    /* triolets : 12 pas pour quatre temps */
    m = base(); m.mask[TR8_RS] = 0xFFF; m.bar = 12; m.div = 3; m.pat = 1;
    begin(fs, &m); m.run = 1; m.start = T + SEC / 25; put(&m); run(buf, (long)(2.03 * fs), 128);
    n = starts(buf, (long)(2.03 * fs), at, 64, (long)(.03 * fs));
    CHECK(n == 12 && fabs(at[11] - at[0] - 11 * 4 * st / 3) <= 2, "triolets : %d pas", n);

    /* tempo changé en route : un nouveau repère, aucun pas perdu ni doublé */
    m = base(); m.mask[TR8_RS] = 0xFFFF; m.pat = 1;
    begin(fs, &m); m.run = 1; m.start = T + SEC / 25; put(&m); run(buf, (long)fs, 128);
    { const int64_t t0 = m.start; m.start = t0 + 8 * SEC / 8; m.pas = 8; m.tempo = 150; put(&m); run(buf + (long)fs, (long)fs, 128);
      n = starts(buf, (long)(2 * fs), at, 64, (long)(.01 * fs));
      CHECK(n == 18 && fabs(at[8] - at[7] - st) <= 2 && fabs(at[9] - at[8] - st * .8) <= 2, "tempo changé au pas 8 : %ld puis %ld trames", n > 9 ? at[8] - at[7] : 0, n > 9 ? at[9] - at[8] : 0); }

    /* autre motif : il attend son repère */
    m = base(); m.mask[TR8_RS] = 0xFFFF; m.pat = 1;
    begin(fs, &m); m.run = 1; m.start = T + SEC / 25; put(&m); run(buf, (long)(.5 * fs), 128);
    m.pat = 2; m.pat0 = 16; m.pas = 16; m.start += 2 * SEC; m.mask[TR8_RS] = 0x0101; put(&m);
    run(buf + (long)(.5 * fs), (long)(3.5 * fs), 128);
    n = starts(buf, (long)(4 * fs), at, 64, (long)(.05 * fs));
    CHECK(n == 18 && S.pat == 2 && fabs(at[16] - at[15] - st) <= 2 && fabs(at[17] - at[16] - 8 * st) <= 2, "motif suivant au début de la mesure : %d départs", n);
    tr8_period(&S, T);
    CHECK(fabs(S.pos - 3.96 * 8) < .01 && S.pat0 == 16 && S.now == T, "relevé : position absolue %.3f", S.pos);

    /* retouche du motif joué : tout de suite */
    m.mask[TR8_RS] = 0; put(&m); run(buf, (long)fs, 128);
    CHECK(!S.act && peak(buf + (long)(.2 * fs), (long)(.5 * fs)) == 0, "pas retirés : silence");

    /* repère en retard : reprise au pas suivant, sans rattraper */
    m = base(); m.mask[TR8_RS] = 0xFFFF; m.pat = 1;
    begin(fs, &m); m.run = 1; m.start = T - (int64_t)(10.3 * SEC / 8); put(&m); run(buf, (long)(.5 * fs), 128);
    n = starts(buf, (long)(.5 * fs), at, 64, (long)(.05 * fs));
    CHECK(n == 4 && fabs(at[0] - .7 * st) <= 2, "repère en retard de 10,3 pas : premier départ à %.2f pas, %d en tout", at[0] / st, n);

    /* même repère reçu en retard en jouant : pas de double */
    m.start = T + (int64_t)(.2 * SEC / 8) - 1000000; put(&m); m.start = T - 2000000; m.pas = 15; put(&m);
    CHECK(S.run && !S.pend, "repère à peine passé : suivi");

    /* repères absurdes : écartés, celui d'avant continue */
    m = base(); m.mask[TR8_RS] = 0xFFFF; m.pat = 1;
    begin(fs, &m); m.run = 1; m.start = T + SEC / 25; put(&m); run(buf, (long)(.5 * fs), 128);
    { tr8_msg_t x = m; const unsigned long b0 = S.bad;
      x.start = T + 60 * SEC; put(&x); x = m; x.tempo = NAN; put(&x); x = m; x.tempo = 5000; put(&x); x = m; x.start = -5; put(&x);
      CHECK(S.bad == b0 + 4 && S.run && !S.pend && S.tempo == 120, "repères absurdes : %lu écartés", S.bad - b0); }
    run(buf, (long)fs, 128);
    CHECK(starts(buf, (long)fs, at, 64, (long)(.05 * fs)) == 8, "le séquenceur continue");
    { tr8_msg_t x = m; const unsigned long b0 = S.bad;      /* dates extrêmes : écartées sans débordement (-fsanitize=undefined) */
      x.start = INT64_MIN; put(&x); x.start = INT64_MAX; put(&x); put(&m);
      CHECK(S.bad == b0 + 2 && S.run && !S.pend, "dates extrêmes, en marche : %lu écartées", S.bad - b0);
      x.run = 0; x.start = INT64_MIN; put(&x); CHECK(!S.run && !S.pend, "date extrême, à l'arrêt : sans effet"); put(&m); }
    m.run = 0; put(&m); run(buf, (long)fs, 128);
    CHECK(!S.run && !S.act, "arrêt : les sons finissent, puis plus rien n'est calculé");
    m.run = 1; m.start = T + SEC / 25; m.pas = 0; put(&m); run(buf, (long)(.3 * fs), 128);
    tr8_halt(&S); run(buf, (long)fs, 128);
    CHECK(!S.run && !S.act && S.lost, "plugin disparu : silence");
}

static void trust(void)
{
    tr8_msg_t m = base(), x;
    int i, k;
    begin(48000, &m);
    x = m; x.crc ^= 1;
    CHECK(!tr8_take(&S, &x, T) && S.bad == 1, "mauvaise somme : refusé");
    x = m; x.magic++; x.crc = tr8_crc(&x, offsetof(tr8_msg_t, crc));
    CHECK(!tr8_take(&S, &x, T), "autre version : refusé");
    CHECK(sizeof(tr8_msg_t) == 352 && offsetof(tr8_msg_t, crc) == 348, "taille du bloc : %u", (unsigned)sizeof(tr8_msg_t));
    for (k = 0; k < 400; k++) {                      /* blocs au hasard, somme juste : ni plantage, ni son hors bornes */
        uint32_t *w = (uint32_t *)(void *)&x;
        for (i = 0; i < (int)(sizeof x / 4); i++) w[i] = (uint32_t)rand() << 17 ^ (uint32_t)rand() << 5 ^ (uint32_t)rand();
        for (i = 0; k % 2 && i < T8P_N; i++) x.p[i] = (float)(rand() % 200 - 50);
        x.magic = TR8_MAGIC;
        if (k % 3) { x.run = 1; x.start = T + rand() % 100000000 - 50000000; x.tempo = 30 + rand() % 271; }
        put(&x);
        CHECK(isfinite(S.tempo) && S.bar >= 1 && S.bar <= 16 && S.parts >= 1 && S.parts <= 2 && S.div >= 1 && S.div <= 8, "motif borné");
        run(buf, 4800, 1 + rand() % 500);
        CHECK(peak(buf, 4800) <= 1.0, "bloc au hasard %d : %.3g", k, peak(buf, 4800));
    }
}

static void demo(const char *dir)
{
    tr8_msg_t m = base();
    m.mask[TR8_BD] = 0x4489; m.mask[TR8_SD] = 0x1010; m.mask[TR8_CP] = 0x1010; m.mask[TR8_CH] = 0x5B5B; m.mask[TR8_OH] = 0x0404; m.mask[TR8_CB] = 0x9248;
    m.mask[TR8_MT] = 0xC000; m.mask[TR8_AC] = 0x1111; m.mask[TR8_CY] = 1; m.pat = 1; m.tempo = 108;
    begin(48000, &m); m.run = 1; m.start = T + SEC / 25; put(&m);
    run(buf, 48000 * 9, 128);
    printf("rythme : crête %.2f\n", peak(buf, 48000 * 9));
    wav(dir, "rythme", buf, 48000 * 9, 48000);
}

static double cost(double fs)                        /* part d'un cœur, tout joué à chaque pas */
{
    tr8_msg_t m = base();
    struct timespec a, b;
    int i;
    for (i = 0; i < TR8_NCH; i++) m.mask[i] = 0xFFFF;
    m.pat = 1; m.tempo = 140;
    begin(fs, &m); m.run = 1; m.start = T; put(&m);
    timespec_get(&a, TIME_UTC);
    run(buf, (long)(LONG * fs) / 2, 128);
    timespec_get(&b, TIME_UTC);
    return 100 * ((b.tv_sec - a.tv_sec) + (b.tv_nsec - a.tv_nsec) * 1e-9) / (LONG / 2.0);
}

#ifndef TR8_NO_FILE
static void put_file(const char *path, tr8_msg_t *m, int64_t beat)
{
    FILE *f = fopen(path, "r+b");
    if (!f) f = fopen(path, "wb");
    m->seq = ++seq;
    m->beat = beat;
    m->crc = tr8_crc(m, offsetof(tr8_msg_t, crc));
    fwrite(m, sizeof *m, 1, f);
    fclose(f);
}

static void file(void)
{
    char path[64];
    tr8_msg_t m = base();
    int64_t t = 500 * SEC;
    snprintf(path, sizeof path, "/tmp/beat88-%ld", (long)getpid());
    unlink(path);
    tr8_init(&S, 48000);
    tr8_poll(&S, path, t);
    CHECK(S.fd < 0 && !S.live && !S.act, "fichier absent : muet");
    m.trig[0] = 7; m.vel[0] = 1; m.mask[0] = 0xFFFF; m.pat = 1; m.run = 1; m.start = t + SEC;
    put_file(path, &m, t);
    t += SEC / 5; tr8_poll(&S, path, t);
    CHECK(S.live && S.pend && !S.hit, "fichier apparu : pris, sans frappe");
    m.trig[0]++; put_file(path, &m, t); tr8_poll(&S, path, t);
    CHECK(S.hit == 1, "frappe lue");
    t += 3 * SEC; tr8_poll(&S, path, t);
    CHECK(!S.live && !S.run && !S.pend, "sans signe de vie : arrêté");
    put_file(path, &m, t); tr8_poll(&S, path, t);
    CHECK(S.live && S.run, "signe de vie : le séquenceur reprend à sa place");
    m.trig[1]++; put_file(path, &m, INT64_MIN); tr8_poll(&S, path, t); put_file(path, &m, INT64_MAX); tr8_poll(&S, path, t); m.trig[1]--;
    CHECK(S.live && S.run && !(S.hit & 2), "signe de vie d'une date extrême : ignoré");
    unlink(path); t += SEC / 5; tr8_poll(&S, path, t);
    CHECK(S.fd < 0 && !S.live && !S.run, "fichier retiré : arrêté");
    CHECK(symlink("/etc/hostname", path) == 0, "lien"); t += SEC / 5; tr8_poll(&S, path, t); CHECK(S.fd < 0, "lien refusé"); unlink(path);
    CHECK(mkfifo(path, 0600) == 0, "tube"); t += SEC / 5; tr8_poll(&S, path, t); CHECK(S.fd < 0, "tube refusé"); unlink(path);
}
#endif

int main(int argc, char **argv)
{
    static const double FS[] = { 44100, 48000, 96000, 192000 };
    int i;
    buf = calloc((size_t)(LONG * 192000), sizeof *buf);
    if (!buf) return 2;
    for (i = 0; i < 4; i++) sounds(FS[i], argc > 1 && i == 1 ? argv[1] : NULL);
    knobs();
    for (i = 0; i < 4; i++) sequencer(FS[i]);
    trust();
#ifndef TR8_NO_FILE
    file();
#endif
    if (argc > 1) demo(argv[1]);
    printf("charge, les onze voies à chaque pas : %.2f %% d'un cœur à 48 kHz, %.2f %% à 96 kHz\n", cost(48000), cost(96000));
    printf("%d contrôles, %d échec(s)\n", count, bad);
    free(buf);
    return bad != 0;
}
