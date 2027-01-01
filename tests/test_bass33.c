/*
 * Essais de plugins/bass33/bass33.h, sans moteur ni carte son :
 *
 *     gcc -O2 -Wall -Wextra -o /tmp/test_bass33 tests/test_bass33.c -lm && /tmp/test_bass33 [DOSSIER]
 *
 * DOSSIER : y écrit aussi quelques motifs en WAV, à écouter. Lecture du fichier du plugin essayée sous Linux seulement.
 */
#ifdef _WIN32
#define TB3_NO_FILE
#endif
#define _GNU_SOURCE
#include "../plugins/bass33/bass33.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static int bad, count;
#define CHECK(ok, ...) do { count++; if (!(ok)) { bad++; printf("ÉCHEC l.%d : ", __LINE__); printf(__VA_ARGS__); puts(""); } } while (0)

#define PERIOD 128
static tb3_t S;
static double *buf;
static uint32_t seq;
static int64_t T0 = 5000000000000LL;             /* « maintenant », en ns ; avance avec les trames rendues */
static double clk;                              /* trames rendues depuis begin() */

static int64_t now(void) { return T0 + (int64_t)llround(clk / S.fs * 1e9); }

static tb3_msg_t base(void)
{
    static const float P[TBP_N] = { -6, 0, 0,  5000, 0, 0, 3000, 0,  0, 60, 50 };
    tb3_msg_t m;
    memset(&m, 0, sizeof m);
    m.magic = TB3_MAGIC;
    m.note = 45;
    m.tempo = 120;
    m.len = 16;
    m.pat = 1;
    memcpy(m.p, P, sizeof P);
    return m;
}

static int put(tb3_msg_t *m)
{
    const tb3_msg_t was = S.m;
    const int had = S.have;
    int r;
    m->seq = ++seq;
    m->crc = tb3_crc(m, offsetof(tb3_msg_t, crc));
    r = tb3_take(&S, m);
    tb3_sync(&S, had ? &was : NULL, now());
    return r;
}

static void begin(double fs, tb3_msg_t *m)
{
    tb3_init(&S, fs);
    S.live = 1;
    clk = 0;
    put(m);
}

static void on(tb3_msg_t *m) { m->trig++; m->gate = 1; put(m); }

/* Rend n trames par périodes ; note dans ev les trames où une note part, dans of celles où elle se relâche. */
static long ev[4096], of[4096];
static int nev, nof;
static long render(double *x, long n)
{
    long i;
    for (i = 0; i < n; i += PERIOD) {
        const int len = n - i < PERIOD ? (int)(n - i) : PERIOD;
        const tb3_msg_t was = S.m;
        tb3_sync(&S, &was, now());
        if (!tb3_render(&S, x + i, len))
            memset(x + i, 0, len * sizeof *x);
        clk += len;
    }
    return n;
}
static long run(double sec) { return render(buf, (long)(S.fs * sec)); }

/* De même, trame par trame : instants exacts des départs et des relâchements. */
static void trace(double sec)
{
    long i, n = (long)(S.fs * sec), t0 = (long)clk;
    nev = nof = 0;
    for (i = 0; i < n; i++) {
        const int g = S.gate;
        const int64_t k = S.k;
        double y = 0;
        tb3_render(&S, &y, 1);
        clk += 1;
        if (nev < 4096 && S.k != k && S.gate && (S.att || S.slide))
            ev[nev++] = t0 + i;
        if (nof < 4096 && !S.gate && g)
            of[nof++] = t0 + i;
    }
}

static double peak(const double *x, long n) { double p = 0; while (n--) p = fmax(p, fabs(x[n])); return p; }
static double rms(const double *x, long n) { double s = 0; long i; for (i = 0; i < n; i++) s += x[i] * x[i]; return sqrt(s / n); }
static double db(double v) { return 20 * log10(fmax(v, 1e-12)); }

static double tone(const double *x, long n, double f, double fs)
{
    double a = 0, b = 0;
    long i;
    for (i = 0; i < n; i++) {
        const double w = 1 - cos(2 * M_PI * i / n), t = 2 * M_PI * f * i / fs;
        a += x[i] * w * cos(t);
        b += x[i] * w * sin(t);
    }
    return 2 * sqrt(a * a + b * b) / n;
}

static double pitch(const double *x, long n, double f0, double fs)
{
    double best = 0, bf = 0, c;
    for (c = -150; c <= 150; c += 2) {
        const double f = f0 * exp2(c / 1200), a = tone(x, n, f, fs);
        if (a > best) { best = a; bf = f; }
    }
    return bf;
}

static double cents(double f, double ref) { return 1200 * log2(f / ref); }

static void wav(const char *dir, const char *name, const double *x, long n, int fs)
{
    char path[600];
    unsigned char h[45] = "RIFF....WAVEfmt \20\0\0\0\1\0\1\0........\2\0\20\0data....";
    uint32_t v;
    FILE *f;
    long i;
    if (!dir)
        return;
    snprintf(path, sizeof path, "%s/%s.wav", dir, name);
    if (!(f = fopen(path, "wb")))
        return;
    v = (uint32_t)(36 + 2 * n); memcpy(h + 4, &v, 4);
    v = (uint32_t)fs;           memcpy(h + 24, &v, 4);
    v = (uint32_t)fs * 2;       memcpy(h + 28, &v, 4);
    v = (uint32_t)(2 * n);      memcpy(h + 40, &v, 4);
    fwrite(h, 1, 44, f);
    for (i = 0; i < n; i++) {
        const int16_t s = (int16_t)lrint(tb3_clamp(x[i] * 1.4, -1, 1) * 32767);
        fwrite(&s, 2, 1, f);
    }
    fclose(f);
}

/* ------------------------------------------------------------------ son */
static void test_rate(double fs)
{
    tb3_msg_t m = base();
    long n;
    int w;
    double a, b;

    m.gate = 1;                                      /* touche tenue au démarrage du moteur */
    begin(fs, &m);
    buf[0] = 7;
    CHECK(!tb3_render(&S, buf, 128) && buf[0] == 7, "%g : sonne sans note", fs);

    for (w = 0; w < 2; w++) {                        /* hauteur, niveau, composante continue */
        long i;
        m = base();
        m.p[TBP_WAVE] = (float)w;
        begin(fs, &m); on(&m);
        n = run(0.8);
        a = cents(pitch(buf + n / 2, n / 2, 110, fs), 110);
        CHECK(fabs(a) <= 2, "%g onde %d : %.1f centièmes d'écart", fs, w, a);
        a = db(peak(buf, n));
        CHECK(a > -16 && a <= -6, "%g onde %d : crête %.1f dBFS pour un niveau de -6", fs, w, a);
        for (a = 0, i = 0; i < n / 2; i++)
            a += buf[n / 2 + i];
        CHECK(fabs(a / (n / 2)) < 0.004, "%g onde %d : composante continue %.4f", fs, w, a / (n / 2));
    }

    /* repliement : dent de scie de 2093 Hz, rien entre ses harmoniques */
    m = base(); m.note = 96;
    begin(fs, &m); on(&m); n = run(0.6);
    a = tone(buf + n / 2, n / 2, 2093.0, fs);
    for (b = 0, w = 1; w < 9; w++)
        b = fmax(b, tone(buf + n / 2, n / 2, 2093.0 * w - 700, fs));
    CHECK(db(b / a) < -45, "%g : repliement à %.1f dB", fs, db(b / a));

    /* résonance à fond : pic à la coupure, et le filtre n'entre pas en oscillation une fois la note finie */
    m = base(); m.p[TBP_CUT] = 1000; m.note = 33;
    begin(fs, &m); on(&m); n = run(0.8);
    a = db(tone(buf + n / 2, n / 2, 990, fs) / tone(buf + n / 2, n / 2, 55, fs));
    m.p[TBP_RES] = 100;
    begin(fs, &m); on(&m); n = run(0.8);
    b = db(tone(buf + n / 2, n / 2, 990, fs) / tone(buf + n / 2, n / 2, 55, fs));
    CHECK(b - a > 20, "%g : résonance de %.1f dB seulement", fs, b - a);
    CHECK(db(peak(buf, n)) <= -6 + 1e-6, "%g : crête %.2f dBFS au-dessus du niveau", fs, db(peak(buf, n)));
    m.gate = 0; put(&m); n = run(0.4);
    CHECK(!S.act && buf[n - 1] == 0.0, "%g : jamais éteint", fs);
    CHECK(db(rms(buf + (long)(0.03 * fs), 256)) < -45, "%g : relâchement trop long", fs);

    /* enveloppe : plus elle est longue, plus l'aigu dure ; accent : plus fort et plus brillant */
    m = base(); m.p[TBP_CUT] = 300; m.p[TBP_ENV] = 70; m.p[TBP_RES] = 40; m.p[TBP_DECAY] = 150;
    begin(fs, &m); on(&m); run(0.5);
    a = tone(buf + (long)(0.2 * fs), (long)(0.1 * fs), 1100, fs);
    m.p[TBP_DECAY] = 1500; begin(fs, &m); on(&m); run(0.5);
    b = tone(buf + (long)(0.2 * fs), (long)(0.1 * fs), 1100, fs);
    CHECK(b > 3 * a, "%g : longueur de l'enveloppe sans effet (%.4f, %.4f)", fs, a, b);
    m.p[TBP_DECAY] = 200; m.p[TBP_ACC] = 80; m.p[TBP_ENV] = 40;
    begin(fs, &m); on(&m); run(0.2);
    a = rms(buf, (long)(0.08 * fs));
    m.acc = 1; begin(fs, &m); on(&m); run(0.2);
    b = rms(buf, (long)(0.08 * fs));
    CHECK(db(b / a) > 2, "%g : accent de %.1f dB", fs, db(b / a));

    /* clavier lié : la hauteur glisse, l'enveloppe ne repart pas */
    m = base(); m.p[TBP_SLIDE] = 200;
    begin(fs, &m); on(&m); run(0.4);
    a = S.fe;
    m.note = 57; put(&m); run(0.05);
    CHECK(S.note > 45.5 && S.note < 56.9 && S.fe < a, "%g : glissé à %.2f", fs, S.note);
    run(0.5);
    CHECK(fabs(S.note - 57) < 0.02 && S.gate, "%g : glissé arrêté à %.3f", fs, S.note);

    S.live = 0; run(0.4);                            /* plugin figé */
    CHECK(!S.act, "%g : note restée sans le plugin", fs);
}

/* ------------------------------------------------------------------ séquenceur */
static uint32_t st(int note, int kind, uint32_t fl) { return (uint32_t)note | (uint32_t)kind << 8 | fl; }

static tb3_msg_t song(double tempo, int64_t start, uint32_t pas)
{
    tb3_msg_t m = base();
    int i;
    for (i = 0; i < 16; i++)
        m.step[i] = st(36 + i, TB3_NOTE, 0);
    m.tempo = (float)tempo;
    m.start = start;
    m.pas = pas;
    m.run = 1;
    return m;
}

static void test_clock(double fs)
{
    const double st120 = fs * 60 / 120 / 4;          /* trames par pas */
    tb3_msg_t m, h;
    int i, ok;
    long d;

    /* départ : 40 ms après, puis tous les pas à leur trame, relâchés à la moitié */
    tb3_init(&S, fs); clk = 0;
    m = song(120, T0 + 40000000, 0);
    begin(fs, &m); trace(3);
    d = llround(0.04 * fs);
    for (ok = 1, i = 0; i < 20; i++)
        ok &= labs(ev[i] - (long)ceil(d + i * st120 - 1e-6)) <= 0 && labs(of[i] - (long)ceil(d + (i + 0.5) * st120 - 1e-6)) <= 0;
    CHECK(nev >= 20 && ok, "%g : départ et pas à la trame près (%ld, %ld)", fs, ev[0], ev[1]);
    CHECK(S.first == 16 && S.pat == 1, "%g : motif repris au pas 16 (%lld)", fs, (long long)S.first);

    /* changement de tempo : nouveau repère, même place dans le motif, l'ancien tient jusque-là */
    begin(fs, &m); trace(0.5);                       /* 0,5 s : pas 3 joué à 0,415 ; le 6 tombe à 0,79 */
    m.pas = 6; m.start = T0 + 40000000 + 6 * 125000000LL; m.tempo = 180;
    put(&m); trace(1);
    CHECK(ev[0] == (long)ceil(d + 4 * st120 - 1e-6) && ev[1] == (long)ceil(d + 5 * st120 - 1e-6) && labs(ev[2] - (long)llround(d + 6 * st120)) <= 1
          && labs(ev[3] - (long)llround(d + 6 * st120 + st120 * 120 / 180)) <= 1, "%g : changement de tempo (%ld %ld %ld %ld)", fs, ev[0], ev[1], ev[2], ev[3]);
    CHECK(S.first == 0 && S.target - 36 == (double)((S.k - 1) % 16), "%g : place perdue au changement de tempo", fs);

    /* repère en retard : pas suivant, un seul, à sa place */
    m = song(120, T0 - 1030000000LL, 0);             /* 1,03 s : 8,24 pas ; le 9 dans 95 ms */
    begin(fs, &m); trace(0.3);
    CHECK(nev == 2 && labs(ev[0] - (long)llround(0.095 * fs)) <= 1 && S.k == 11, "%g : retard : %d pas, le premier à %ld", fs, nev, ev[0]);
    CHECK(S.target == 36 + 10, "%g : retard : pas %g joué", fs, S.target - 36);
    m = song(120, T0 - 86400000000000LL * 3 - 10000000, 0);      /* trois jours : pas de rattrapage */
    begin(fs, &m); trace(0.3);
    CHECK(nev >= 2 && nev <= 3, "%g : retard de trois jours : %d pas", fs, nev);

    /* repère absurde : écarté, l'ancien continue ; seul, il ne démarre rien */
    m = song(120, T0, 0);
    begin(fs, &m); trace(0.2);
    for (i = 0; i < 6; i++) {
        h = m;
        if (i == 0) h.tempo = NAN;
        if (i == 1) h.tempo = 1e9f;
        if (i == 2) h.start = INT64_MAX;
        if (i == 3) h.start = INT64_MIN;
        if (i == 4) h.pas = 0xFFFFFFFFu;
        if (i == 5) h.tempo = -120;
        begin(fs, &h); trace(0.3);
        CHECK(nev == 0 && !S.ref.on, "%g : repère absurde %d : %d pas", fs, i, nev);
        begin(fs, &m); trace(0.2); put(&h); trace(0.3);
        CHECK(S.ref.on && nev == 2 && S.ref.inc > 0, "%g : repère absurde %d en jouant : %d pas", fs, i, nev);
    }

    /* deux instruments, même repère, périodes différentes : même trame */
    {
        static tb3_t B;
        long a, b;
        m = song(133.7, T0 + 41234567, 0);
        begin(fs, &m);
        a = tb3_frame(&S.ref, 1.0);
        tb3_init(&B, fs); B.live = 1; m.crc = tb3_crc(&m, offsetof(tb3_msg_t, crc)); tb3_take(&B, &m);
        tb3_sync(&B, NULL, T0 + (int64_t)llround(480 / fs * 1e9));       /* reçu une période plus tard */
        b = tb3_frame(&B.ref, 1.0) - B.ref.fr;
        CHECK(labs((a + (long)llround(0.041234567 * fs)) - (b + 480)) <= 1, "%g : deux lecteurs décalés (%ld)", fs, (a + (long)llround(0.041234567 * fs)) - (b + 480));
    }

    /* arrêt : relâchée, puis plus rien */
    m = song(120, T0, 0);
    begin(fs, &m); trace(0.51);
    m.run = 0; put(&m); trace(0.3);
    CHECK(nev == 0 && !S.act && !tb3_render(&S, buf, 128) && S.at_pos == -1.0, "%g : arrêt", fs);
}

static void test_pattern(void)
{
    const double fs = 48000, sp = fs * 60 / 120 / 4;
    tb3_msg_t m = song(120, T0, 0);
    int i;
    double lo, hi;

    /* shuffle : pas impairs retardés, pas pairs en place */
    m.p[TBP_SHUF] = 66;
    begin(fs, &m); trace(0.6);
    CHECK(ev[0] == 0 && labs(ev[1] - (long)(sp * 1.32)) <= 1 && labs(ev[2] - (long)(2 * sp)) <= 1, "shuffle : %ld %ld %ld", ev[0], ev[1], ev[2]);

    /* silence, note prolongée, glissé, accent */
    m = song(120, T0, 0);
    m.step[0] = st(36, TB3_NOTE, 0); m.step[1] = st(0, TB3_TIE, 0); m.step[2] = st(0, TB3_REST, 0);
    m.step[3] = st(40, TB3_NOTE, TB3_GLIDE | TB3_ACCENT); m.step[4] = st(52, TB3_NOTE, 0); m.step[5] = st(0, TB3_REST, 0);
    begin(fs, &m); trace(0.74);
    CHECK(nof == 2 && labs(of[0] - (long)(1.5 * sp)) <= 1 && labs(of[1] - (long)(4.5 * sp)) <= 1, "prolongée et glissé : relâchées à %ld, %ld", of[0], of[1]);
    CHECK(nev == 3 && ev[1] == (long)(3 * sp) && ev[2] == (long)(4 * sp), "départs : %d", nev);
    begin(fs, &m); trace(4.3 * sp / fs);
    CHECK(S.slide && S.acc && !S.att && S.note > 40.2 && S.note < 52, "glissé en cours : %.2f", S.note);

    /* accents à la suite : la charge s'accumule */
    m = song(130, T0, 0);
    m.p[TBP_ACC] = 100; m.p[TBP_DECAY] = 200;
    for (i = 0; i < 16; i++) m.step[i] = st(36, TB3_NOTE, i > 3 ? TB3_ACCENT : 0);
    begin(fs, &m);
    trace(4.95 * 60 / 130 / 4); lo = S.cap;
    trace(3 * 60.0 / 130 / 4); hi = S.cap;
    CHECK(lo > 0.05 && hi > lo * 1.2, "charge d'accent : %.3f puis %.3f", lo, hi);

    /* nouveau motif : à la fin du précédent ; motif joué retouché : tout de suite */
    m = song(120, T0, 0); m.len = 4;
    begin(fs, &m); trace(1.5 * sp / fs);
    m.step[2] = st(70, TB3_NOTE, 0); put(&m); trace(sp / fs);
    CHECK(S.target == 70, "retouche : %.0f", S.target);
    m.pat = 2; m.len = 3; for (i = 0; i < 3; i++) m.step[i] = st(80 + i, TB3_NOTE, 0);
    put(&m); trace(sp / fs);
    CHECK(S.target == 39 && S.pat == 1, "motif suivant trop tôt : %.0f", S.target);
    trace(sp / fs);
    CHECK(S.target == 80 && S.pat == 2 && S.first == 4, "motif suivant : %.0f au pas %lld", S.target, (long long)S.first);
    trace(3 * sp / fs);
    CHECK(S.target == 80 && S.first == 7, "motif de 3 pas : %.0f, %lld", S.target, (long long)S.first);

    /* clavier par-dessus le motif, puis le motif reprend */
    m = song(120, T0, 0);
    begin(fs, &m); trace(1.2 * sp / fs);
    m.note = 60; on(&m); trace(2 * sp / fs);
    CHECK(S.target == 60 && S.gate && S.key, "clavier : %.0f", S.target);
    m.gate = 0; put(&m); trace(0.1 * sp / fs);
    CHECK(!S.gate, "clavier : pas relâché");
    trace(sp / fs);
    CHECK(S.target == 40 && !S.key, "motif repris : %.0f", S.target);

    /* plugin disparu : tout s'arrête ; revenu : reprise en place */
    S.live = 0; put(&m); trace(0.2);
    CHECK(!S.ref.on && !S.act, "motif sans plugin");
    S.live = 1; put(&m); trace(0.3);
    CHECK(S.ref.on && S.target == 36 + (S.k - 1) % 16, "motif au retour du plugin");
}

static void test_hostile(void)
{
    tb3_msg_t m = song(120, T0, 0), h;
    long n, i, t;
    double pk = 0;
    int k, ok = 1;
    begin(48000, &m);
    h = m; h.seq = ++seq; h.crc = tb3_crc(&h, offsetof(tb3_msg_t, crc)) ^ 1;
    CHECK(!tb3_take(&S, &h), "mauvaise somme acceptée");
    h = m; h.magic++; h.crc = tb3_crc(&h, offsetof(tb3_msg_t, crc));
    CHECK(!tb3_take(&S, &h), "autre version acceptée");
    srand(1);
    for (t = 0; t < 4000; t++) {
        for (k = 0; k < TBP_N; k++)
            if (rand() % 4 == 0) {
                const double r = rand() / (double)RAND_MAX;
                m.p[k] = rand() % 40 == 0 ? (rand() & 1 ? NAN : INFINITY) : (float)(TB3_LO[k] + r * (TB3_HI[k] - TB3_LO[k]) * 1.1);
            }
        for (k = 0; k < 16; k++)
            if (rand() % 8 == 0)
                m.step[k] = (uint32_t)rand() * 2654435761u;
        m.note = rand() % 60 == 0 ? NAN : (float)(rand() % 140);
        m.acc = rand() % 60 == 0 ? NAN : (float)(rand() & 1);
        m.gate = rand() & 1;
        m.trig += rand() & 1;
        m.run = rand() % 5 > 0;
        m.len = rand() % 10 ? (uint32_t)rand() % 20 : 0xFFFFFFFFu;
        m.pat = (uint32_t)rand() % 3;
        if (rand() % 10 == 0) { m.tempo = (float)(rand() % 300); m.start = now() + (rand() % 2000 - 1000) * 1000000LL; m.pas = (uint32_t)rand() % 4 ? (uint32_t)rand() % 64 : 0xFFFFFFF0u; }
        S.live = rand() % 20 > 0;
        put(&m);
        n = run(0.01);
        for (i = 0; i < n; i++) {
            ok &= isfinite(buf[i]) != 0;
            pk = fmax(pk, fabs(buf[i]));
        }
    }
    CHECK(ok, "valeur non finie");
    CHECK(pk <= pow(10, -3 / 20.0) + 1e-6, "crête %.2f au-dessus du niveau le plus haut", pk);
}

/* Réglages changés en jouant : aucun saut plus grand que ceux du son lui-même. */
static void test_clicks(void)
{
    tb3_msg_t m = base();
    long n, i;
    double q = 0, c = 0;
    m.p[TBP_CUT] = 200; m.note = 33;
    begin(48000, &m); on(&m); n = run(0.5);
    for (i = n / 2; i < n; i++) q = fmax(q, fabs(buf[i] - buf[i - 1]));
    m.p[TBP_CUT] = 150; m.p[TBP_LEVEL] = -20; m.p[TBP_RES] = 40; m.p[TBP_WAVE] = 1; m.p[TBP_DRIVE] = 20;
    put(&m); n = run(0.2);
    for (i = 1; i < n; i++) c = fmax(c, fabs(buf[i] - buf[i - 1]));
    CHECK(c < 3 * q, "saut de %.4f (son : %.4f)", c, q);
    begin(48000, &m); on(&m); run(0.1);
    CHECK(fabs(buf[0]) < 0.01, "départ à %.3f", buf[0]);
}

#ifndef TB3_NO_FILE
static void save(const char *path, tb3_msg_t *m, int64_t beat, size_t size, int neuf)
{
    int fd = open(path, O_WRONLY | O_CREAT | (neuf ? O_TRUNC : 0), 0644);
    m->seq = ++seq;
    m->beat = beat;
    m->crc = tb3_crc(m, offsetof(tb3_msg_t, crc));
    if (fd < 0 || pwrite(fd, m, size, 0) != (ssize_t)size)
        perror(path);
    close(fd);
}

static void test_file(void)
{
    char dir[] = "/tmp/bass33XXXXXX", path[64];
    int64_t t = T0;
    tb3_msg_t m = song(120, t + 1000000000, 0);
    if (!mkdtemp(dir))
        return;
    snprintf(path, sizeof path, "%s/voice", dir);
    tb3_init(&S, 48000);
    tb3_poll(&S, path, t);
    CHECK(S.fd < 0 && !S.live && !S.ref.on, "fichier absent");
    save(path, &m, t, sizeof m, 1);
    tb3_poll(&S, path, t += TB3_OPEN_NS);
    CHECK(S.live && S.ref.on && S.ref.fr == -(int64_t)(0.9 * 48000), "premier bloc : départ dans %lld trames", (long long)-S.ref.fr);
    tb3_poll(&S, path, t + TB3_STALE_NS + 1);
    CHECK(!S.live && !S.ref.on, "plugin figé pas vu");
    m.beat = INT64_MIN;
    save(path, &m, INT64_MIN, sizeof m, 0);
    tb3_poll(&S, path, t);
    CHECK(!S.live, "heure absurde acceptée");
    unlink(path);                                    /* plugin relancé */
    m.run = 0;
    save(path, &m, t, sizeof m, 1);
    tb3_poll(&S, path, t += 2 * TB3_OPEN_NS);
    CHECK(S.live && !S.ref.on, "nouveau fichier : lu, à l'arrêt");
    unlink(path);
    tb3_poll(&S, path, t += 2 * TB3_OPEN_NS);
    CHECK(!S.live && S.fd < 0, "fichier disparu");
    save(path, &m, t, 40, 1);
    tb3_poll(&S, path, t += 2 * TB3_OPEN_NS);
    CHECK(!S.live, "fichier trop court accepté");
    unlink(path);
    if (mkfifo(path, 0644) == 0) {                   /* ne doit pas bloquer la boucle audio */
        tb3_poll(&S, path, t += 2 * TB3_OPEN_NS);
        CHECK(S.fd < 0, "tube accepté");
        unlink(path);
    }
    if (symlink("/etc/passwd", path) == 0) {
        tb3_poll(&S, path, t += 2 * TB3_OPEN_NS);
        CHECK(S.fd < 0, "lien accepté");
        unlink(path);
    }
    rmdir(dir);
}
#endif

/* Un motif à écouter, et la charge : 8 s, résonance haute. */
static void demo(const char *dir)
{
    static const int N[16] = { 33, 33, 45, 33, 36, 33, 48, 45, 33, 31, 33, 45, 33, 40, 43, 45 };
    static const char *F = "A.gA..Gag.A.gAG.";   /* A : accent ; g : glissé ; G, a : les deux ou un silence */
    tb3_msg_t m = base();
    int i;
    long n;
    clock_t c;
    m.tempo = 130; m.start = T0; m.run = 1;
    for (i = 0; i < 16; i++)
        m.step[i] = st(N[i], F[i] == 'a' ? TB3_REST : TB3_NOTE, (F[i] == 'A' || F[i] == 'G' ? TB3_ACCENT : 0) | (F[i] == 'g' || F[i] == 'G' ? TB3_GLIDE : 0));
    m.p[TBP_CUT] = 420; m.p[TBP_RES] = 85; m.p[TBP_ENV] = 55; m.p[TBP_DECAY] = 350; m.p[TBP_ACC] = 75; m.p[TBP_DRIVE] = 15;
    begin(48000, &m);
    c = clock();
    n = run(8);
    printf("charge : %.2f %% d'un cœur d'ici à 48 kHz\n", 100.0 * (clock() - c) / CLOCKS_PER_SEC / 8);
    printf("motif : crête %.1f dBFS, efficace %.1f dBFS\n", db(peak(buf, n)), db(rms(buf, n)));
    wav(dir, "acid-scie", buf, n, 48000);
    m.p[TBP_WAVE] = 1; m.p[TBP_CUT] = 700; m.p[TBP_ENV] = 35; m.p[TBP_DRIVE] = 45;
    begin(48000, &m); n = run(8);
    printf("carré : crête %.1f dBFS, efficace %.1f dBFS\n", db(peak(buf, n)), db(rms(buf, n)));
    wav(dir, "acid-carre", buf, n, 48000);
}

int main(int argc, char **argv)
{
    static const double RATES[] = { 44100, 48000, 96000, 192000 };
    int i;
    buf = calloc(192000 * 9, sizeof *buf);
    CHECK(sizeof(tb3_msg_t) == 176 && offsetof(tb3_msg_t, crc) == 172, "taille du bloc : %d", (int)sizeof(tb3_msg_t));
    CHECK(tb3_crc("123456789", 9) == 0xCBF43926u, "CRC-32");
    for (i = 0; i < 4; i++) {
        test_rate(RATES[i]);
        test_clock(RATES[i]);
    }
    test_pattern();
    test_hostile();
    test_clicks();
#ifndef TB3_NO_FILE
    test_file();
#endif
    demo(argc > 1 ? argv[1] : NULL);
    printf("%d vérifications, %d échec(s)\n", count, bad);
    free(buf);
    return bad != 0;
}
