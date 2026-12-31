/*
 * Essais de plugins/synth/synth.h, sans moteur ni carte son :
 *
 *     gcc -O2 -Wall -Wextra -o /tmp/test_synth tests/test_synth.c -lm && /tmp/test_synth [DOSSIER]
 *
 * DOSSIER : y écrit aussi quelques notes en WAV, à écouter. Lecture du fichier du plugin essayée sous Linux seulement.
 */
#ifdef _WIN32
#define SYN_NO_FILE
#endif
#define _GNU_SOURCE
#include "../plugins/synth/synth.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static int bad, count;
#define CHECK(ok, ...) do { count++; if (!(ok)) { bad++; printf("ÉCHEC l.%d : ", __LINE__); printf(__VA_ARGS__); puts(""); } } while (0)

static syn_t S;
static double *buf;
static uint32_t seq;

static syn_msg_t base(void)
{
    static const float P[SYP_N] = { -12, 0, 0,  SYW_SAW, 0, 100,  SYW_SAW, 0, 0, 0,  SYW_SAW, 0, 0, 0,  0, 18000, 0, 0, 0, 0,
                                    1, 100, 100, 50,  1, 100, 100, 50,  0, 5, 0, 0 };
    syn_msg_t m;
    memset(&m, 0, sizeof m);
    m.magic = SYN_MAGIC;
    m.note = 69;
    m.vel = 1;
    memcpy(m.p, P, sizeof P);
    return m;
}

static int put(syn_msg_t *m)
{
    m->seq = ++seq;
    m->crc = syn_crc(m, offsetof(syn_msg_t, crc));
    return syn_take(&S, m);
}

static void on(syn_msg_t *m) { m->trig++; m->gate = 1; put(m); }

static void begin(double fs, syn_msg_t *m)
{
    syn_init(&S, fs);
    S.live = 1;
    put(m);
}

/* Rend sec secondes, par périodes de 128 trames ; renvoie leur nombre de trames. */
static long run(double fs, double sec)
{
    const long n = (long)(fs * sec);
    long i;
    for (i = 0; i < n; i += 128) {
        const int len = n - i < 128 ? (int)(n - i) : 128;
        if (!syn_render(&S, buf + i, len))
            memset(buf + i, 0, len * sizeof *buf);
    }
    return n;
}

static double peak(const double *x, long n) { double p = 0; while (n--) p = fmax(p, fabs(x[n])); return p; }
static double rms(const double *x, long n) { double s = 0; long i; for (i = 0; i < n; i++) s += x[i] * x[i]; return sqrt(s / n); }
static double db(double v) { return 20 * log10(fmax(v, 1e-12)); }

/* Amplitude de la composante à f (fenêtre de Hann). */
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

/* Fréquence autour de f0 (± un demi-ton et demi), au plus fort. */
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
        const int16_t s = (int16_t)lrint(syn_clamp(x[i] * 2, -1, 1) * 32767);
        fwrite(&s, 2, 1, f);
    }
    fclose(f);
}

static void test_rate(double fs)
{
    syn_msg_t m = base();
    long n;
    int w, i;
    double a, b;

    /* muet tant qu'aucune note n'est déclenchée, même touche tenue au démarrage du moteur */
    m.gate = 1;
    begin(fs, &m);
    CHECK(!syn_render(&S, buf, 128), "%g : sonne sans note", fs);

    /* hauteur juste, niveau, chaque onde */
    for (w = 0; w < SYW_N; w++) {
        m = base();
        m.p[SYP_W1] = (float)w;
        begin(fs, &m);
        on(&m);
        n = run(fs, 0.6);
        a = cents(pitch(buf + n / 2, n / 2, 440, fs), 440);
        CHECK(fabs(a) <= 2, "%g onde %d : %.1f centièmes d'écart", fs, w, a);
        a = db(peak(buf + n / 2, n / 2));
        CHECK(a > -20 && a < -6, "%g onde %d : crête %.1f dBFS", fs, w, a);
        for (a = 0, i = 0; i < n / 2; i++)
            a += buf[n / 2 + i];
        CHECK(fabs(a / (n / 2)) < 0.002, "%g onde %d : composante continue %.4f", fs, w, a / (n / 2));
    }

    /* repliement : dent de scie de 2093 Hz (do 7), rien entre ses harmoniques */
    m = base();
    m.note = 96;
    begin(fs, &m);
    on(&m);
    n = run(fs, 0.6);
    a = tone(buf + n / 2, n / 2, 2093.0, fs);
    b = 0;
    for (i = 1; i < 9; i++)
        b = fmax(b, tone(buf + n / 2, n / 2, 2093.0 * i - 700, fs));
    CHECK(db(b / a) < -45, "%g : repliement à %.1f dB", fs, db(b / a));

    /* filtre : 24 dB par octave, fréquence de coupure à sa place (-12 dB : quatre étages à -3 dB) */
    m = base();
    m.p[SYP_W1] = SYW_TRI;
    m.note = 93;                                     /* 1760 Hz, presque sinusoïdal */
    begin(fs, &m); on(&m); n = run(fs, 0.5);
    a = tone(buf + n / 2, n / 2, 1760, fs);
    m.p[SYP_CUT] = 1760; begin(fs, &m); on(&m); run(fs, 0.5);
    b = db(tone(buf + n / 2, n / 2, 1760, fs) / a);
    CHECK(fabs(b + 12) < 1.2, "%g : %.1f dB à la coupure", fs, b);
    m.p[SYP_CUT] = 220; begin(fs, &m); on(&m); run(fs, 0.5);
    a = tone(buf + n / 2, n / 2, 1760, fs);
    m.p[SYP_CUT] = 110; begin(fs, &m); on(&m); run(fs, 0.5);
    b = db(tone(buf + n / 2, n / 2, 1760, fs) / a);
    CHECK(fabs(b + 24) < 1.5, "%g : pente %.1f dB par octave", fs, b);

    /* résonance au maximum, oscillateurs fermés : le filtre siffle seul, à sa fréquence, niveau tenu */
    m = base();
    m.p[SYP_L1] = 0;
    m.p[SYP_NOISE] = 1;
    m.p[SYP_RES] = 100;
    m.p[SYP_CUT] = 1000;
    begin(fs, &m); on(&m); n = run(fs, 1.0);
    a = pitch(buf + n / 2, n / 2, 1000, fs);
    CHECK(fabs(cents(a, 1000)) < 60, "%g : auto-oscillation à %.0f Hz", fs, a);
    a = db(peak(buf + n / 2, n / 2));
    CHECK(a > -30 && a < -6, "%g : auto-oscillation à %.1f dBFS", fs, a);

    /* relâchement : silence exact ensuite, plus rien à calculer */
    m = base();
    begin(fs, &m); on(&m); run(fs, 0.3);
    m.gate = 0; put(&m);
    n = run(fs, 0.5);
    CHECK(db(rms(buf + (long)(0.05 * fs), 256)) < -45, "%g : relâchement trop long", fs);
    CHECK(!S.act && buf[n - 1] == 0.0, "%g : jamais éteint", fs);

    /* attaque de 100 ms : au quart du temps, loin du sommet ; à la fin, au sommet */
    m = base();
    m.p[SYP_AA] = 100;
    begin(fs, &m); on(&m); run(fs, 0.4);
    a = rms(buf + (long)(0.02 * fs), (long)(0.01 * fs)) / rms(buf + (long)(0.2 * fs), (long)(0.1 * fs));
    b = rms(buf + (long)(0.095 * fs), (long)(0.01 * fs)) / rms(buf + (long)(0.2 * fs), (long)(0.1 * fs));
    CHECK(a > 0.25 && a < 0.55 && b > 0.93, "%g : attaque %.2f puis %.2f", fs, a, b);

    /* glissé : part de l'ancienne note, arrive à la nouvelle */
    m = base();
    m.p[SYP_GLIDE] = 400;
    m.note = 57;
    begin(fs, &m); on(&m); run(fs, 1.0);
    m.note = 69; put(&m);
    n = run(fs, 1.0);
    a = S.note;
    CHECK(fabs(a - 69) < 0.01, "%g : glissé arrêté à %.3f", fs, a);
    CHECK(tone(buf, (long)(0.02 * fs), 220, fs) > tone(buf, (long)(0.02 * fs), 440, fs) * 1.3, "%g : pas de glissé", fs);

    /* plugin figé : la note tenue se relâche */
    m = base();
    begin(fs, &m); on(&m); run(fs, 0.2);
    S.live = 0;
    run(fs, 0.5);
    CHECK(!S.act, "%g : note restée sans le plugin", fs);
}

static void test_hostile(void)
{
    syn_msg_t m = base(), h;
    long n, i, t;
    double pk = 0;
    int k, ok = 1;
    begin(48000, &m);
    h = m; h.crc ^= 1; h.seq = ++seq;
    CHECK(!syn_take(&S, &h), "mauvaise somme acceptée");
    h = m; h.magic++; h.crc = syn_crc(&h, offsetof(syn_msg_t, crc));
    CHECK(!syn_take(&S, &h), "autre version acceptée");
    /* valeurs folles et changements permanents : jamais de valeur non finie, jamais plus de 0 dBFS + 12 */
    srand(1);
    for (t = 0; t < 1500; t++) {
        for (k = 0; k < SYP_N; k++)
            if (rand() % 4 == 0) {
                const double r = rand() / (double)RAND_MAX;
                m.p[k] = rand() % 40 == 0 ? (rand() & 1 ? NAN : INFINITY) : (float)(SYN_LO[k] + r * (SYN_HI[k] - SYN_LO[k]) * 1.1);
            }
        m.note = rand() % 60 == 0 ? NAN : (float)(rand() % 140);
        m.bend = (float)(rand() % 60 - 30);
        m.mod = (float)(rand() % 3) * 0.5f;
        m.gate = rand() & 1;
        m.trig += rand() & 1;
        put(&m);
        n = run(48000, 0.01);
        for (i = 0; i < n; i++) {
            ok &= isfinite(buf[i]) != 0;
            pk = fmax(pk, fabs(buf[i]));
        }
    }
    CHECK(ok, "valeur non finie");
    CHECK(pk < 4, "crête %.2f", pk);
}

/* Réglages et note changés en jouant : aucun saut plus grand que ceux du son lui-même. */
static void test_clicks(void)
{
    syn_msg_t m = base();
    long n, i;
    double q = 0, c = 0;
    m.p[SYP_W1] = SYW_TRI;
    m.note = 45;
    begin(48000, &m); on(&m);
    n = run(48000, 0.5);
    for (i = n / 2; i < n; i++)
        q = fmax(q, fabs(buf[i] - buf[i - 1]));
    m.p[SYP_CUT] = 300; m.p[SYP_LEVEL] = -30; m.p[SYP_L2] = 60; m.p[SYP_W2] = SYW_TRI; m.p[SYP_RES] = 50; m.vel = 0.5f;
    put(&m);
    n = run(48000, 0.2);
    for (i = 1; i < n; i++)
        c = fmax(c, fabs(buf[i] - buf[i - 1]));
    CHECK(c < 2 * q, "saut de %.4f (son : %.4f)", c, q);
    /* départ et arrêt de note */
    m = base(); m.p[SYP_W1] = SYW_TRI; m.note = 45; m.p[SYP_AA] = 3; m.p[SYP_AR] = 20;
    begin(48000, &m); on(&m);
    run(48000, 0.2);
    CHECK(fabs(buf[0]) < 0.01, "départ à %.3f", buf[0]);
}

#ifndef SYN_NO_FILE
static int64_t now_ns(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (int64_t)t.tv_sec * 1000000000 + t.tv_nsec;
}

static void save(const char *path, syn_msg_t *m, int64_t beat, size_t size, int neuf)
{
    int fd = open(path, O_WRONLY | O_CREAT | (neuf ? O_TRUNC : 0), 0644);
    m->seq = ++seq;
    m->beat = beat;
    m->crc = syn_crc(m, offsetof(syn_msg_t, crc));
    if (fd < 0 || pwrite(fd, m, size, 0) != (ssize_t)size)
        perror(path);
    close(fd);
}

static void test_file(void)
{
    char dir[] = "/tmp/synthXXXXXX", path[64];
    syn_msg_t m = base();
    int64_t t = now_ns();
    if (!mkdtemp(dir))
        return;
    snprintf(path, sizeof path, "%s/voice", dir);
    syn_init(&S, 48000);
    syn_poll(&S, path, t);
    CHECK(S.fd < 0 && !S.live, "fichier absent");
    save(path, &m, t, sizeof m, 1);
    syn_poll(&S, path, t += SYN_OPEN_NS);
    CHECK(S.live && !S.fresh, "premier bloc");
    m.trig++; m.gate = 1;
    save(path, &m, t, sizeof m, 0);
    syn_poll(&S, path, t);
    CHECK(S.live && S.fresh, "note pas vue");
    syn_poll(&S, path, t + SYN_STALE_NS + 1);
    CHECK(!S.live, "plugin figé pas vu");
    unlink(path);                                    /* plugin relancé */
    save(path, &m, t, sizeof m, 1);
    S.fresh = 0;
    syn_poll(&S, path, t += 2 * SYN_OPEN_NS);
    CHECK(S.live && !S.fresh, "nouveau fichier : lu, sans note de lui-même");
    unlink(path);
    syn_poll(&S, path, t += 2 * SYN_OPEN_NS);
    CHECK(!S.live && S.fd < 0, "fichier disparu");
    save(path, &m, t, 40, 1);
    syn_poll(&S, path, t += 2 * SYN_OPEN_NS);
    CHECK(!S.live, "fichier trop court accepté");
    unlink(path);
    if (mkfifo(path, 0644) == 0) {                   /* ne doit pas bloquer la boucle audio */
        syn_poll(&S, path, t += 2 * SYN_OPEN_NS);
        CHECK(S.fd < 0, "tube accepté");
        unlink(path);
    }
    if (symlink("/etc/passwd", path) == 0) {
        syn_poll(&S, path, t += 2 * SYN_OPEN_NS);
        CHECK(S.fd < 0, "lien accepté");
        unlink(path);
    }
    rmdir(dir);
}
#endif

int main(int argc, char **argv)
{
    const char *dir = argc > 1 ? argv[1] : NULL;
    static const double RATES[] = { 44100, 48000, 96000, 192000 };
    syn_msg_t m;
    clock_t c;
    long n;
    int i;
    buf = calloc(192000 * 4, sizeof *buf);
    CHECK(sizeof(syn_msg_t) == 176 && offsetof(syn_msg_t, crc) == 172, "taille du bloc : %d", (int)sizeof(syn_msg_t));
    CHECK(syn_crc("123456789", 9) == 0xCBF43926u, "CRC-32");
    for (i = 0; i < 4; i++)
        test_rate(RATES[i]);
    test_hostile();
    test_clicks();
#ifndef SYN_NO_FILE
    test_file();
#endif
    /* charge : trois oscillateurs, 4 s de son */
    m = base();
    m.p[SYP_L2] = m.p[SYP_L3] = 80; m.p[SYP_NOISE] = 10; m.p[SYP_CUT] = 400; m.p[SYP_RES] = 60; m.p[SYP_ENV] = 4;
    m.p[SYP_D2] = 0.1f; m.p[SYP_D3] = -12; m.note = 36; m.p[SYP_FD] = 800; m.p[SYP_FS] = 20;
    begin(48000, &m); on(&m);
    c = clock();
    n = run(48000, 4);
    printf("charge : %.2f %% d'un cœur d'ici à 48 kHz\n", 100.0 * (clock() - c) / CLOCKS_PER_SEC / 4);
    wav(dir, "basse", buf, n, 48000);
    printf("%d vérifications, %d échec(s)\n", count, bad);
    free(buf);
    return bad != 0;
}
