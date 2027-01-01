/*
 * Essais de plugins/sampler/sampler.h, sans moteur ni carte son :
 *
 *     gcc -O2 -Wall -Wextra -o /tmp/test_sampler tests/test_sampler.c -lm -lpthread && /tmp/test_sampler
 *     /tmp/test_sampler charge        seulement la charge : moyenne et pire période (aussi sur un Pi, compilé ailleurs)
 *     /tmp/test_sampler banque FICHIER    la banque fabriquée par kit.py : acceptée, chaque son joué, entier et à 24 kHz
 *
 *     /tmp/test_sampler fils          seulement la lecture des fichiers et les deux fils (Linux)
 *
 * Lecture des fichiers du plugin essayée sous Linux seulement.
 */
#ifdef _WIN32
#define SMP_NO_FILE
#endif
#define _GNU_SOURCE
#include "../plugins/sampler/sampler.h"
#include <stdio.h>
#include <stdlib.h>
#include <time.h>

static int bad, count;
#define CHECK(ok, ...) do { count++; if (!(ok)) { bad++; printf("ÉCHEC l.%d : ", __LINE__); printf(__VA_ARGS__); puts(""); } } while (0)
#define SEC 1000000000LL
#define N   (192000 * 6)

static smp_t S;
static smp_msg_t M;
static smp_songf_t G;
static double buf[N], ref[N];
static uint32_t seq, ids = 100;
static int64_t T;                   /* horloge de l'essai, ns */

/* ------------------------------------------------------------------ banque d'essai */
enum { SINE, STEP, DC, HIGH, LONG_, NSND };         /* sinus 1 kHz ; rampe ; valeur constante ; sinus 9 kHz ; long */
static const uint32_t LEN[NSND] = { 48000, 4801, 24000, 48000, 480000 };

static smp_bankf_t *bank(uint32_t id, size_t *size)
{
    uint32_t i, k, at = 2, frames = 2;
    smp_bankf_t *f;
    int16_t *d;
    for (i = 0; i < NSND; i++) frames += LEN[i] + 5 + LEN[i] / 2 + 5;
    *size = sizeof *f + (size_t)frames * 2;
    f = calloc(1, *size);
    if (!f) exit(2);
    d = (int16_t *)(void *)(f + 1);
    f->magic = SMP_BANK_MAGIC; f->id = id; f->frames = frames; f->sounds = NSND;
    for (i = 0; i < NSND; i++) {
        int h;
        for (h = 0; h < 2; h++) {
            const uint32_t n = LEN[i] >> h;
            const double w = 2 * M_PI * (i == HIGH ? 9000.0 : i == LONG_ ? 437.0 : 1000.0) / (48000 >> h);
            if (h) f->snd[i].half = at; else { f->snd[i].off = at; f->snd[i].len = n; }
            for (k = 0; k < n; k++)
                d[at + k] = (int16_t)(i == DC ? 10000 : i == STEP ? (int)(k << h) : lrint(10000 * sin(w * k)));
            at += n + 5;
        }
    }
    f->crc = smp_crc(smp_crc(0, f, offsetof(smp_bankf_t, crc)), d, (size_t)frames * 2);
    return f;
}

static void give_bank(uint32_t id)
{
    size_t n;
    smp_bankf_t *f = bank(id, &n);
    smp_bank_t *old;
    CHECK(smp_bank_ok(f, n), "banque d'essai refusée");
    old = smp_bank_ready(&S, f, n);
    free(old->f);
    old->f = NULL;
}

/* ------------------------------------------------------------------ ce que ferait le plugin */
static int put(void)
{
    M.seq = ++seq;
    M.beat = T;
    M.crc = smp_crc(0, &M, offsetof(smp_msg_t, crc));
    { const int r = smp_take(&S, &M, T); S.live = 1; return r; }
}

static int song(void)                                /* écrit la séquence, comme le fil de lecture la lirait */
{
    G.magic = SMP_SONG_MAGIC;
    G.id = ++ids;
    G.crc = smp_crc(0, &G, offsetof(smp_songf_t, crc));
    memcpy(&S.song[S.w_song].f, &G, sizeof G);
    M.song = G.id;
    return smp_song_ready(&S);
}

static void begin(double fs)
{
    int i;
    for (i = 0; i < 3; i++) free(S.bank[i].f);
    smp_init(&S, fs);
    T = 1000 * SEC;
    memset(&M, 0, sizeof M);
    M.magic = SMP_MAGIC; M.tempo = 120; M.level = -6; M.pat = 1; M.bank = 7;
    memset(&G, 0, sizeof G);
    G.pat = 1; G.len = 384;
    for (i = 0; i < SMP_PADS; i++) { G.pad[i].sound = (uint32_t)i % NSND; G.pad[i].loop = SMP_NONE; G.pad[i].vol = 100; }
    give_bank(7);
    song();
    put();
}

static void hit(uint32_t pad, uint32_t vel) { M.hit[M.nhit++ % SMP_HITS] = pad | vel << 8; put(); }
static void ev(int tick, int pad, int vel, int len) { const smp_ev_t e = { (uint16_t)tick, (uint8_t)pad, (uint8_t)vel, (uint16_t)len, 0 }; G.ev[G.nev++] = e; }
static void play(void) { M.run = 1; M.start = T + SEC / 25; M.pas = M.pat0 = 0; put(); }

static int run(double *out, long n, int per)
{
    long i;
    int on = 0;
    for (i = 0; i < n; i += per) {
        const int len = n - i < per ? (int)(n - i) : per;
        smp_period(&S, T);
        if (smp_render(&S, out + i, len)) on++;
        else memset(out + i, 0, (size_t)len * sizeof *out);
        T += llround(len * 1e9 / S.fs);
    }
    return on;
}

static double peak(const double *b, long n) { double p = 0; long i; for (i = 0; i < n; i++) p = fmax(p, fabs(b[i])); return p; }
static double jump(const double *b, long n) { double p = 0; long i; for (i = 1; i < n; i++) p = fmax(p, fabs(b[i] - b[i - 1])); return p; }

static double power(const double *b, long n, double f, double fs)
{
    const double c = cos(2 * M_PI * f / fs), s = sin(2 * M_PI * f / fs);
    double re = 0, im = 0, x = 1, y = 0, t;
    long i;
    for (i = 0; i < n; i++) { const double w = .5 - .5 * cos(2 * M_PI * i / n); re += w * b[i] * x; im += w * b[i] * y; t = x * c - y * s; y = x * s + y * c; x = t; }
    return 4 * sqrt(re * re + im * im) / n;
}

static int starts(const double *b, long n, long *at, int max, long gap)
{
    long i, quiet = gap;
    int c = 0;
    for (i = 0; i < n; i++) {
        if (fabs(b[i]) > 1e-3) { if (quiet >= gap && c < max) at[c++] = i; quiet = 0; }
        else quiet++;
    }
    return c;
}

static double full(void) { return 10000 / 32768.0 * pow(10, -6 / 20.0); }        /* crête d'un son d'essai, au niveau -6 */

static void sounds(double fs)
{
    const long n = (long)(1.2 * fs);
    long i;
    double a, e = 0;
    begin(fs);
    CHECK(run(buf, 4096, 256) == 0 && !S.act, "au repos : rien n'est calculé");
    hit(SINE, 127);
    run(buf, n, 256);
    a = peak(buf, n);
    CHECK(fabs(a / full() - 1) < .01, "%.0f Hz : crête %.4f, attendue %.4f", fs, a, full());
    for (i = 8; i < (long)(.9 * fs); i++) e = fmax(e, fabs(buf[i] - full() * sin(2 * M_PI * 1000 * i / fs)));
    CHECK(e < full() * .002, "%.0f Hz : sinus rendu à %.5f près", fs, e / full());
    CHECK(!S.act && run(buf, 4096, 256) == 0, "fini : plus rien n'est calculé");

    /* hauteur */
    G.pad[SINE].tune = 12; song(); put(); hit(SINE, 127); run(buf, n, 256);
    CHECK(power(buf, (long)(.4 * fs), 2000, fs) > .95 * full(), "une octave plus haut");
    CHECK(peak(buf + (long)(.52 * fs), (long)(.3 * fs)) == 0, "une octave plus haut : deux fois plus court");
    G.pad[SINE].tune = -12; song(); put(); hit(SINE, 127); run(buf, n, 256);
    CHECK(power(buf, (long)fs, 500, fs) > .95 * full(), "une octave plus bas");
    G.pad[HIGH].tune = 12; song(); put(); run(buf, (long)fs, 256); hit(HIGH, 127); run(buf, n, 256);
    if (fs == 48000) CHECK(S.v[0].src == 2, "une octave plus haut à 48 kHz : version à 24 kHz");
    if (fs == 192000) CHECK(S.v[0].src == 1, "une octave plus haut à 192 kHz : version entière");

    /* refrappé pendant qu'il sonne, étouffé, volé : jamais de saut plus grand que ceux du son */
    begin(fs); G.pad[DC + 5].group = G.pad[DC].group = 3; song(); put();
    hit(DC, 127); run(buf, (long)(.05 * fs), 100); hit(DC, 127); run(ref, 64, 64);
    CHECK(ref[0] > 1.8 * full() && ref[0] < 2.02 * full() && fabs(ref[63 * (fs < 50000)] - full()) < 1.1 * full(), "refrappé : la fin de l'ancien s'éteint à côté");
    hit(DC + 5, 127); run(buf, (long)(.05 * fs), 100);
    CHECK(S.act == 1 && fabs(buf[(long)(.02 * fs)] - full()) < .01 * full(), "groupe : le premier est étouffé (%d voix)", S.act);
    begin(fs);
    for (i = 0; i < 16; i++) { G.pad[i].sound = LONG_; G.pad[i].vol = 20; }
    G.pad[16].sound = LONG_; song(); put();
    for (i = 0; i < 16; i++) { hit((uint32_t)i, 127); run(buf, 16, 16); }
    CHECK(S.act == 16, "seize voix : %d", S.act);
    hit(16, 127); run(buf, 256, 256);
    { int k, zero = 0; for (k = 0; k < 16; k++) zero |= S.v[k].on && S.v[k].pad == 0; CHECK(S.act == 16 && !zero, "dix-septième : la plus ancienne cède"); }
}

/* La voix se calcule par quatre trames, le reste une à une : le partage ne doit pas s'entendre (hauteurs, rampes, boucles).
 * Ancienne et nouvelle boucle : identiques sur PC ; sur le Pi, l'arrondi diffère (multiplication et addition fusionnées). Écart simulé
 * sur PC avec cette fusion : environ -145 dB sous la pleine échelle. L'essai compare donc avec une tolérance, jamais par empreinte. */
static void groups(double fs)
{
    static const int LOT[] = { 1, 3, 4, 5, 7, 64 };
    static float a[6][4000];
    const uint32_t snd[] = { SINE, STEP, HIGH, LONG_ };
    int k, i, l;
    double far = 0;
    begin(fs);
    for (k = 0; k < 24; k++) {
        G.pad[k].sound = snd[k % 4]; G.pad[k].tune = (float)(k * 2) - 23.7f; G.pad[k].vol = 40.0f + (float)k; G.pad[k].hold = 1;
        G.pad[k].loop = 200; G.pad[k].start = k % 3 ? 90 : 0; G.pad[k].end = 1200 + 100 * (uint32_t)k;
    }
    song(); smp_period(&S, T); smp_turn(&S);
    for (k = 0; k < 24; k++) {
        memset(a, 0, sizeof a);
        for (l = 0; l < 6; l++) {
            smp_v_t *v;
            for (i = 0; i < SMP_VOICES; i++) S.v[i].on = 0;
            smp_hit(&S, (uint32_t)k, 100, -1);
            for (v = S.v; !v->on; v++) { }
            for (i = 0; i < 4000; i += LOT[l]) {
                if (i == 420) smp_ramp(v, .3f, 1000);                               /* 420 : au bord de chaque lot, sauf 64 */
                smp_voice(&S, v, a[l] + i, i + LOT[l] > 4000 ? 4000 - i : LOT[l]);
            }
            if (LOT[l] == 64) continue;
            for (i = 0; i < 4000; i++) far = fmax(far, fabs(a[l][i] - a[0][i]));
        }
        for (i = 0; i < 420; i++) far = fmax(far, fabs(a[5][i] - a[0][i]));
    }
    S.res = S.tail = 0;
    CHECK(far < .002, "%.0f Hz, par quatre ou une à une : écart de %.5f sur 32768", fs, far);
}

static void pads(void)
{
    const double fs = 48000;
    long i;
    /* début et fin : une tranche d'une rampe */
    begin(fs);
    G.pad[STEP].start = 1000; G.pad[STEP].end = 2000; song(); put(); hit(STEP, 127); run(buf, 4800, 256);
    CHECK(fabs(buf[500] * 32768 / pow(10, -.3) - 1500) < 1, "début : %.1f", buf[500] * 32768 / pow(10, -.3));
    CHECK(peak(buf + 1200, 3000) == 0 && buf[999] > .9 * buf[998], "fin : à sa place");
    CHECK(jump(buf, 4800) < .12 * buf[998], "tranche : début et fin sans clic (saut %.3f)", jump(buf, 4800) / buf[998]);
    CHECK(fabs(buf[1000] - buf[999]) < .02 * buf[999], "la fin s'éteint à partir de la dernière valeur");
    /* bornes folles */
    G.pad[STEP].start = 99999999; G.pad[STEP].end = 88888888; song(); put(); hit(STEP, 127); run(buf, 4800, 256);
    CHECK(!S.act, "début au-delà de la fin : une trame, sans plantage");
    /* une fois : le relâchement ne fait rien, la boucle non plus */
    begin(fs); G.pad[SINE].loop = 24000; song(); put(); hit(SINE, 127); run(buf, 4800, 256); hit(SINE, 0); run(buf, 24000, 256);
    CHECK(S.act == 1, "une fois : pas arrêté au relâchement");
    run(buf, 48000, 256); CHECK(!S.act, "une fois : jamais en boucle");
    /* tenu, avec une boucle de vingt périodes */
    G.pad[SINE].hold = 1; G.pad[SINE].loop = 48000 - 960; song(); put(); hit(SINE, 127); run(buf, 48000 * 5, 256);
    CHECK(S.act == 1 && fabs(peak(buf + 48000 * 4, 48000) - full()) < .01 * full(), "tenu : la boucle dure");
    CHECK(jump(buf, 48000 * 5) < full() * .1322, "boucle : sans saut, %.4f", jump(buf, 48000 * 5) / full());
    hit(SINE, 0); run(buf, 4800, 256);
    CHECK(!S.act && peak(buf + 400, 4000) == 0 && jump(buf, 4800) < full() * .14, "relâché : éteint en 8 ms");
    /* retouche pendant que ça sonne */
    hit(SINE, 127); run(buf, 4800, 256); G.pad[SINE].vol = 50; song(); put(); run(buf, 4800, 256);
    CHECK(fabs(peak(buf + 1000, 3000) - full() / 4) < .01 * full(), "volume retouché : la voix suit");
    /* force */
    begin(fs); hit(SINE, 1); run(buf, 4800, 256);
    CHECK(fabs(peak(buf, 4800) / full() - .15) < .01, "frappe la plus faible");
    /* tout à la fois */
    begin(fs); M.level = -3;
    for (i = 0; i < 16; i++) M.hit[M.nhit++ % SMP_HITS] = (uint32_t)(i + 16) | 127u << 8;
    put(); run(buf, 9600, 256);
    CHECK(S.act >= 12 && peak(buf, 9600) <= 1.0, "seize frappes d'un coup : crête %.3f", peak(buf, 9600));
    for (i = 0; i < 40; i++) M.hit[M.nhit++ % SMP_HITS] = 1u | 127u << 8;
    put(); run(buf, 256, 256); CHECK(S.nhit == M.nhit, "plus de frappes que le bloc n'en garde");
    M.hit[M.nhit++ % SMP_HITS] = 200u | 127u << 8; M.hit[M.nhit++ % SMP_HITS] = 1u | 9999u << 8; put(); run(buf, 256, 256);
}

/* pads tenus : aucune note ne reste bloquée */
static void stuck(void)
{
    const double fs = 48000;
    int i;
    /* autre motif où ce pad n'est plus tenu, puis relâché */
    begin(fs); G.pad[0].sound = LONG_; G.pad[0].hold = 1; G.pad[0].loop = 1000; song(); put(); hit(0, 127); run(buf, 4800, 256);
    G.pat = M.pat = 2; G.pad[0].hold = 0; song(); put(); run(buf, 48000, 256);
    CHECK(S.act == 1 && S.pat == 2, "autre motif : la voix tenue continue");
    hit(0, 0); run(buf, 4800, 256); CHECK(!S.act, "relâchée ensuite : éteinte, même si le pad n'est plus tenu dans ce motif");
    /* plus de seize frappes entre deux lectures, le relâchement parmi les perdues */
    begin(fs); G.pad[0].sound = LONG_; G.pad[0].hold = 1; G.pad[0].loop = 1000; G.pad[1].sound = DC; G.pad[1].end = 100; song(); put(); hit(0, 127); run(buf, 4800, 256);
    M.hit[M.nhit++ % SMP_HITS] = 0;
    for (i = 0; i < 16; i++) M.hit[M.nhit++ % SMP_HITS] = 1u | 100u << 8;
    put(); run(buf, 9600, 256); CHECK(!S.act, "relâchement perdu : les sons tenus à la main s'éteignent (%d voix)", S.act);
    /* seize frappes tout juste : rien de perdu, la note tenue reste */
    hit(0, 127); run(buf, 4800, 256);
    for (i = 0; i < 16; i++) M.hit[M.nhit++ % SMP_HITS] = 1u | 100u << 8;
    put(); run(buf, 9600, 256); CHECK(S.act == 1, "seize frappes d'un coup : la note tenue reste");
}

static int banks(void) { int i, n = 0; for (i = 0; i < 3; i++) n += S.bank[i].f != NULL; return n; }
static void drop(int all) { smp_bank_t *b = smp_bank_old(&S, all); free(b->f); b->f = NULL; }        /* ce que fait smp_load */

/* mémoire des banques, demandes au fil de lecture */
static void memory(void)
{
    int64_t t;
    int n;
    begin(48000); hit(LONG_, 127); run(buf, 4800, 256);
    CHECK(banks() == 1 && S.act == 1, "une banque");
    give_bank(8); CHECK(banks() == 2, "une autre posée : deux"); M.bank = 8; put(); run(buf, 256, 256);
    CHECK(smp_asked(&S), "prise : le fil de lecture est réveillé pour libérer l'ancienne");
    drop(0); CHECK(banks() == 1 && S.bank[S.bk].f->id == 8 && S.q_bank == SMP_NONE, "une seule ensuite, sans rien relire");
    give_bank(9); drop(0); CHECK(banks() == 2 && smp_bank_there(&S, 9) && !smp_bank_there(&S, 8), "posée, pas encore prise : gardée");
    drop(1); CHECK(banks() == 1 && !smp_bank_there(&S, 9), "posée, puis remplacée avant d'être prise : libérée avant d'en lire une autre");
    /* banque 0 */
    hit(LONG_, 127); run(buf, 4800, 256); CHECK(S.act == 1, "elle joue"); smp_asked(&S);
    M.bank = 0; put(); run(buf, 4800, 256);
    CHECK(!S.act && peak(buf + 200, 4000) == 0 && jump(buf + 1, 200) < full(), "banque 0 : voix coupées");
    CHECK(smp_asked(&S) && S.q_bank == 0 && !S.bank[S.bk].f, "banque 0 : le fil de lecture est réveillé");
    drop(1); CHECK(banks() == 0, "banque 0 : mémoire rendue");
    hit(LONG_, 127); run(buf, 4800, 256); CHECK(!S.act, "banque 0 : muet");
    M.bank = 9; put(); smp_period(&S, T); CHECK(smp_asked(&S) && S.q_bank == 9, "puis une autre : demandée aussitôt");
    give_bank(9); run(buf, 256, 256); hit(LONG_, 127); run(buf, 4800, 256); CHECK(S.act == 1, "et jouée");
    /* une banque arrive alors qu'on n'en veut plus */
    M.bank = 0; put(); run(buf, 256, 256); drop(1); give_bank(9); run(buf, 512, 256);
    CHECK(smp_asked(&S) && S.q_bank == 0 && !S.bank[S.bk].f && !S.act, "arrivée trop tard : rendue"); drop(1); CHECK(banks() == 0, "et libérée");
    /* introuvable : redemandée de moins en moins souvent */
    M.bank = 5; put(); smp_period(&S, T); smp_asked(&S);
    for (n = 0, t = T; t < T + 300 * SEC; t += SEC / 10) { smp_period(&S, t); n += smp_asked(&S); }
    CHECK(n >= 6 && n <= 9, "banque refusée : %d demandes en cinq minutes", n);
}

/* ------------------------------------------------------------------ séquenceur */
static void sequencer(double fs)
{
    const double st = fs / 8;                        /* trames d'une double croche à 120 */
    const long sec = (long)fs;
    long at[128];
    int n, k;
    double worst = 0;
#define SHORT(p) do { G.pad[p].sound = DC; G.pad[p].end = 480; } while (0)
    begin(fs); SHORT(0);
    for (k = 0; k < 16; k += 4) ev(k * 24, 0, 127, 24);
    song(); put(); play(); run(buf, 4 * sec, 128);
    n = starts(buf, 4 * sec, at, 128, sec / 50);
    CHECK(n == 8, "quatre temps, deux mesures : %d", n);
    for (k = 0; k < n; k++) worst = fmax(worst, fabs(at[k] - (.04 * fs + k * 4 * st)));
    CHECK(worst <= 2, "à leur place à la trame près : %.1f", worst);
    begin(fs); SHORT(0);
    for (k = 0; k < 16; k += 4) ev(k * 24, 0, 127, 24);
    song(); put(); play(); run(ref, 4 * sec, 441);
    { long d[128]; const int m = starts(ref, 4 * sec, d, 128, sec / 50); int same = m == n; for (k = 0; k < m && k < n; k++) same &= labs(d[k] - at[k]) <= 1; CHECK(same, "autres périodes : mêmes instants"); }

    /* retouche du motif joué, à chaque période : aucun événement perdu ni doublé */
    begin(fs); SHORT(0);
    for (k = 0; k < 16; k++) ev(k * 24, 0, 127, 24);
    song(); put(); play();
    for (k = 0; k < (int)(4 * sec / 128); k++) { G.pad[9].vol = (float)(k % 100); song(); put(); run(buf + (long)k * 128, 128, 128); }
    n = starts(buf, (long)k * 128, at, 128, sec / 100);
    CHECK(n == 32, "séquence réécrite à chaque période : %d départs sur 32", n);

    /* tempo changé en route */
    begin(fs); SHORT(0);
    for (k = 0; k < 16; k++) ev(k * 24, 0, 127, 24);
    song(); put(); play(); run(buf, sec, 128);
    M.start += SEC; M.pas = 8; M.tempo = 150; put(); run(buf + sec, sec, 128);
    n = starts(buf, 2 * sec, at, 128, sec / 100);
    CHECK(n == 18 && fabs(at[8] - at[7] - st) <= 2 && fabs(at[9] - at[8] - .8 * st) <= 2, "tempo changé au pas 8 : %d départs", n);

    /* autre motif : il attend son repère, même chargé longtemps avant ; chargé en retard, il entre à sa place */
    for (k = 0; k < 2; k++) {
        int j;
        begin(fs); SHORT(0);
        for (j = 0; j < 16; j++) ev(j * 24, 0, 127, 24);
        song(); put(); play(); run(buf, sec / 2, 128);
        G.nev = 0; ev(0, 0, 127, 24); ev(192, 0, 127, 24); G.pat = M.pat = 2; M.pat0 = M.pas = 16; M.start += 2 * SEC;
        if (!k) { song(); put(); run(buf + sec / 2, 7 * sec / 2, 128); }
        else { put(); run(buf + sec / 2, 2 * sec, 128); song(); put(); run(buf + 5 * sec / 2, 3 * sec / 2, 128); }
        n = starts(buf, 4 * sec, at, 128, sec / 100);
        if (!k) CHECK(n == 18 && S.pat == 2 && fabs(at[17] - at[16] - 8 * st) <= 2, "motif suivant à la mesure : %d départs", n);
        else CHECK(S.pat == 2 && fabs(at[n - 1] - (.04 * fs + 24 * st)) <= 2, "motif arrivé en retard : pris à sa place, %d départs", n);
        smp_period(&S, T);
        CHECK(fabs(S.pos - 3.96 * 8) < .01 && S.pat0 == 16, "relevé : position %.3f", S.pos);
    }

    /* note tenue : sa durée ; arrêt : elle est relâchée */
    begin(fs); G.pad[0].sound = LONG_; G.pad[0].hold = 1; G.pad[0].loop = 0; ev(0, 0, 127, 48); song(); put(); play(); run(buf, sec, 128);
    n = (int)sec; while (n > 0 && fabs(buf[n - 1]) < 1e-3) n--;
    CHECK(fabs(n - (.04 + .25 + .007) * fs) < .004 * fs, "note tenue de deux pas : %.3f s", n / fs - .04);
    G.ev[0].len = 60000; song(); put(); run(buf, 2 * sec, 128); CHECK(S.act == 1, "note longue"); M.run = 0; put(); run(buf, sec / 10, 128);
    CHECK(!S.act && !S.run, "arrêt : note relâchée");

    /* relancé aussitôt, sans que l'arrêt ait été vu */
    begin(fs); SHORT(0); for (k = 0; k < 16; k++) ev(k * 24, 0, 127, 24);
    song(); put(); play(); run(buf, sec, 128); play(); run(buf, sec, 128);
    CHECK(starts(buf + (long)(.045 * fs), sec - (long)(.045 * fs), at, 128, sec / 100) >= 7, "relancé : rejoue depuis le début");

    /* repères absurdes */
    { smp_msg_t x = M; const unsigned long b0 = S.bad;
      M.start = T + 60 * SEC; put(); M = x; M.tempo = NAN; put(); M = x; M.tempo = 5000; put(); M = x; M.start = INT64_MIN; put(); M.start = INT64_MAX; put(); M = x; put();
      CHECK(S.bad == b0 + 5 && S.run && !S.pend && S.tempo == 120, "repères absurdes : %lu écartés", S.bad - b0); }
    smp_halt(&S); run(buf, sec / 10, 128);
    CHECK(!S.run && !S.act && S.lost && run(buf, 1024, 128) == 0, "plugin disparu : silence");
}

/* ------------------------------------------------------------------ rien n'est cru */
static uint32_t rnd(void) { return (uint32_t)rand() << 17 ^ (uint32_t)rand() << 5 ^ (uint32_t)rand(); }

static void trust(void)
{
    size_t size, i;
    smp_bankf_t *f;
    int k;
    CHECK(sizeof(smp_msg_t) == 128 && offsetof(smp_msg_t, crc) == 124, "voice : %u octets", (unsigned)sizeof(smp_msg_t));
    CHECK(sizeof(smp_songf_t) == 6168 && sizeof(smp_padf_t) == 32 && sizeof(smp_ev_t) == 8, "song : %u octets", (unsigned)sizeof(smp_songf_t));
    CHECK(sizeof(smp_bankf_t) == 1556, "bank : %u octets d'en-tête", (unsigned)sizeof(smp_bankf_t));
    CHECK(smp_crc(0, "123456789", 9) == 0xCBF43926u && smp_crc(smp_crc(0, "1234", 4), "56789", 5) == 0xCBF43926u, "somme : celle de zlib");
    begin(48000);
    M.seq = ++seq; M.crc = 1; CHECK(!smp_take(&S, &M, T) && S.bad == 1, "mauvaise somme : refusé");
    M.magic++; CHECK(!put(), "autre version : refusé"); M.magic--;
    G.magic++; memcpy(&S.song[S.w_song].f, &G, sizeof G); CHECK(!smp_song_ready(&S), "séquence d'une autre version : refusée"); G.magic--;
    f = bank(9, &size);
    CHECK(smp_bank_ok(f, size) && !smp_bank_ok(f, size - 2) && !smp_bank_ok(f, 100) && !smp_bank_ok(f, SMP_BANK_MAX + 2u), "banque : taille vérifiée");
    ((char *)f)[size - 1] ^= 1; CHECK(!smp_bank_ok(f, size), "banque : un bit changé, refusée"); ((char *)f)[size - 1] ^= 1;
    for (k = 0; k < 2000; k++) {                     /* table au hasard, somme juste : seules passent celles qui tiennent dans la banque */
        smp_bankf_t h = *f, *g = f;
        for (i = 0; i < 3; i++) ((uint32_t *)(void *)&g->snd[k % NSND])[i] = k & 1 ? rnd() : rnd() % (f->frames + 8);
        { const uint32_t o = g->snd[k % NSND].off, l = g->snd[k % NSND].len, a = g->snd[k % NSND].half;
          const int in = (!l || (o >= 2 && (uint64_t)o + l + 3 <= g->frames)) && l <= g->frames && o <= g->frames && (!a || (a >= 2 && (uint64_t)a + l / 2 + 3 <= g->frames));
          if (!in || k % 50 == 0) { g->crc = smp_crc(smp_crc(0, g, offsetof(smp_bankf_t, crc)), g + 1, (size_t)g->frames * 2 * (size_t)in);
              CHECK(smp_bank_ok(g, size) == in, "table au hasard : %u %u %u", o, l, a); } }
        *f = h;
    }
    free(f);
    for (k = 0; k < 600; k++) {                      /* séquences et blocs au hasard, sommes justes */
        uint32_t *w = (uint32_t *)(void *)&G;
        if (k % 100 == 0) begin(k % 200 ? 44100 : 96000);
        for (i = 0; i < sizeof G / 4; i++) w[i] = rnd();
        if (k % 3) for (i = 0; i < SMP_PADS; i++) { smp_padf_t *p = &G.pad[i]; p->sound %= 6; p->start %= 50000; p->end %= 60000; p->loop %= 60000; p->hold %= 2; p->group %= 5; p->vol = (float)(rand() % 101); p->tune = (float)(rand() % 60 - 30); }
        if (k % 3) { G.len = 1 + rnd() % 1600; G.nev = rnd() % 600; for (i = 0; i < SMP_EVENTS; i++) { G.ev[i].tick = (uint16_t)(i * G.len / 512); G.ev[i].pad %= 64; G.ev[i].vel %= 128; } }
        G.pat = M.pat = (uint32_t)k / 4;
        CHECK(song(), "séquence au hasard, somme juste : prise, bornée");
        for (i = 0; i < SMP_HITS; i++) M.hit[i] = k & 1 ? rnd() : rnd() % 64 | (rnd() % 128) << 8;
        M.nhit += rnd() % 20; M.run = 1; M.start = T + (int64_t)(rnd() % 100000000) - 50000000; M.tempo = (float)(30 + rnd() % 271); M.pas = k % 5 ? rnd() % 64 : rnd(); M.pat0 = k % 7 ? M.pas : rnd();
        if (k % 4 == 0) M.level = NAN; else M.level = -6;
        put(); run(buf, 4800, 1 + rand() % 500);
        CHECK(peak(buf, 4800) <= 1.0, "au hasard %d : %.3g", k, peak(buf, 4800));
        if (k % 90 == 50) give_bank(20 + (uint32_t)k);
    }
    /* banque changée pendant une note */
    begin(48000); hit(DC, 127); run(buf, 4800, 256); M.bank = 8; put(); give_bank(8); run(buf, 4800, 256);
    CHECK(!S.act && buf[0] > .85 * full() && peak(buf + 200, 4000) == 0 && S.bank[S.bk].f->id == 8, "banque changée : voix éteintes sans clic");
    hit(DC, 127); run(buf, 4800, 256); CHECK(S.act == 1, "puis les pads jouent la nouvelle");
    /* demandes au fil de lecture */
    begin(48000); smp_period(&S, T); smp_asked(&S); smp_period(&S, T + SEC); CHECK(!smp_asked(&S), "à jour : rien de demandé");
    M.song = 4242; put(); smp_period(&S, T); CHECK(smp_asked(&S) && !smp_asked(&S) && S.q_song == 4242, "autre séquence : demandée une fois");
    smp_period(&S, T + 1000); CHECK(!smp_asked(&S), "pas redemandée aussitôt"); smp_period(&S, T + SEC / 5); CHECK(smp_asked(&S), "redemandée ensuite");
}

/* ------------------------------------------------------------------ charge */
static double now(void)                             /* temps de processeur de ce fil, là où il se mesure */
{
    struct timespec t;
#ifndef _WIN32
    clock_gettime(CLOCK_THREAD_CPUTIME_ID, &t);
#else
    timespec_get(&t, TIME_UTC);
#endif
    return (double)t.tv_sec + (double)t.tv_nsec * 1e-9;
}

static int up(const void *a, const void *b) { const double x = *(const double *)a, y = *(const double *)b; return (x > y) - (x < y); }

/* Seize voix sans arrêt, hauteurs aiguës, une séquence de 512 événements à 300 : moyenne, 99,9e centile et pire période. */
static void cost(double fs, int per)
{
    const long np = (long)(8 * fs / per);
    double *t = malloc((size_t)np * sizeof *t), sum = 0;
    long i;
    int k;
    if (!t) exit(2);
    begin(fs);
    for (k = 0; k < SMP_PADS; k++) { G.pad[k].sound = LONG_; G.pad[k].tune = (float)(k % 24 - 8); G.pad[k].vol = 40; G.pad[k].hold = 1; G.pad[k].loop = 1000; G.pad[k].start = 100; }
    for (k = 0; k < SMP_EVENTS; k++) ev(k * 3 / 4, k * 7 % 64, 100, 400);
    song(); put(); M.tempo = 300; play();
    run(buf, (long)(.5 * fs / per) * per, per);
    for (i = 0; i < np; i++) {
        double a;
        if (i % 40 == 0) { G.pad[3].vol = (float)(i % 100); song(); }            /* un bouton qu'on tourne */
        put();
        a = now(); run(buf, per, per); t[i] = now() - a;
        sum += t[i];
    }
    qsort(t, (size_t)np, sizeof *t, up);
    printf("%6.0f Hz, périodes de %4d, %2d voix : moyenne %.2f %% d'un cœur, 99,9 %% des périodes sous %.2f %%, la pire %.2f %%\n", fs, per, S.act,
           100 * sum / ((double)np * per / fs), 100 * t[np - 1 - np / 1000] * fs / per, 100 * t[np - 1] * fs / per);
    CHECK(S.act == 16, "seize voix : %d", S.act);
    free(t);
}

/* Vraie banque : acceptée ; chaque son joué une octave plus haut est le même dans ses deux versions, et ne sature jamais. */
static void real(const char *path)
{
    FILE *f = fopen(path, "rb");
    smp_bankf_t *b = malloc(SMP_BANK_MAX + 1u);
    size_t n;
    uint32_t i, low = 0;
    if (!f || !b) { bad++; perror(path); free(b); if (f) fclose(f); return; }
    n = fread(b, 1, SMP_BANK_MAX + 1u, f);
    fclose(f);
    CHECK(smp_bank_ok(b, n), "banque de %u octets refusée", (unsigned)n);
    if (bad) { free(b); return; }
    begin(48000);
    { smp_bank_t *old = smp_bank_ready(&S, b, n); free(old->f); old->f = NULL; }
    M.bank = b->id;
    CHECK(b->sounds <= SMP_PADS, "un pad par son");
    for (i = 0; i < b->sounds; i++) { G.pad[i].sound = i; G.pad[i].tune = 12; }
    song(); put(); run(buf, 512, 256);
    for (i = 0; i < b->sounds; i++) {
        const long len = b->snd[i].len / 2 + 200;
        const uint32_t half = b->snd[i].half;
        double e = 0, p = 0, all = 0, lp = 0, lq = 0;
        long k;
        hit(i, 127);
        run(buf, len, 256); CHECK(!S.act, "son %u : fini à l'heure", i);
        b->snd[i].half = 0; hit(i, 127); run(ref, len, 256); b->snd[i].half = half;
        for (k = 0; k < len; k++) {                  /* comparés sous 1 kHz : au-dessus, l'une est filtrée et l'autre repliée */
            lp += (buf[k] - lp) * .12; lq += (ref[k] - lq) * .12;
            e += (lp - lq) * (lp - lq); p += lq * lq; all += ref[k] * ref[k];
        }
        low += p > .05 * all;                        /* cymbales : rien de grave, sinon le repliement que la version à 24 kHz évite */
        CHECK(e < .1 * p || p <= .05 * all, "son %u : les deux versions diffèrent (%.3f)", i, e / p);
        CHECK(peak(buf, len) <= 1 && peak(buf, len) > .1, "son %u : crête %.2f", i, peak(buf, len));
    }
    printf("%u sons, dont %u comparés dans leurs deux versions\n", b->sounds, low);
    CHECK(low >= b->sounds / 2, "trop peu de sons comparés : %u", low);
}

#ifndef SMP_NO_FILE
static char DIR[64], P[3][96];

static void put_file(const char *path, const void *a, size_t n)      /* comme le plugin : complet dès qu'il a son nom */
{
    char tmp[128];
    FILE *f;
    snprintf(tmp, sizeof tmp, "%s.tmp", path);
    f = fopen(tmp, "wb");
    if (!f || fwrite(a, 1, n, f) != n || fclose(f) || rename(tmp, path)) { bad++; perror(path); }
}

static void put_voice(int64_t beat)
{
    FILE *f = fopen(P[0], "r+b");
    M.seq = ++seq; M.beat = beat; M.crc = smp_crc(0, &M, offsetof(smp_msg_t, crc));
    if (!f) { put_file(P[0], &M, sizeof M); return; }
    fwrite(&M, sizeof M, 1, f);
    fclose(f);
}

/* la banque redemandée, comme après l'attente : le fil de lecture est réveillé, lit, et ce qu'il pose est pris */
#define AGAIN() do { S.t_bank -= 100 * SEC; put_voice(t); smp_poll(&S, P[0], t); CHECK(smp_asked(&S) && S.q_bank == 7, "redemandée"); \
                     smp_load(&S, DIR); CHECK(S.q_bank == SMP_NONE, "demande prise"); smp_poll(&S, P[0], t); } while (0)

static void files(void)
{
    static const char *const NAME[3] = { "voice", "song", "bank" };
    int64_t t = 500 * SEC;
    size_t size;
    smp_bankf_t *f;
    int i;
    begin(48000);
    snprintf(DIR, sizeof DIR, "/tmp/sampler-%ld/", (long)getpid());
    if (mkdir(DIR, 0700)) { bad++; perror(DIR); return; }
    for (i = 0; i < 3; i++) snprintf(P[i], sizeof P[i], "%s%s", DIR, NAME[i]);
    f = S.bank[S.box_bank & 3].f; free(f); for (i = 0; i < 3; i++) if (S.bank[i].f != f) free(S.bank[i].f);
    smp_init(&S, 48000);
    smp_poll(&S, P[0], t);
    CHECK(S.fd < 0 && !S.live && !smp_asked(&S), "fichier absent : muet, rien de demandé");
    f = bank(7, &size);
    G.magic = SMP_SONG_MAGIC; G.id = M.song = 77; G.crc = smp_crc(0, &G, offsetof(smp_songf_t, crc));
    put_file(P[1], &G, sizeof G);
    t += SEC / 5; put_voice(t); smp_poll(&S, P[0], t);
    CHECK(S.live && smp_asked(&S), "plugin apparu : le fil de lecture est réveillé");
    smp_load(&S, DIR); t += 2666667; put_voice(t); smp_poll(&S, P[0], t);
    CHECK(S.seen == 77 && !S.bank[S.bk].f, "séquence lue ; banque absente : on attend");
    put_file(P[2], f, size - 2); AGAIN(); CHECK(!S.bank[S.bk].f, "banque trop courte : refusée");
    unlink(P[2]); CHECK(symlink("/etc/hostname", P[2]) == 0, "lien"); AGAIN(); CHECK(!S.bank[S.bk].f, "banque : lien refusé"); unlink(P[2]);
    CHECK(mkfifo(P[2], 0600) == 0, "tube"); AGAIN(); CHECK(!S.bank[S.bk].f, "banque : tube refusé"); unlink(P[2]);
    put_file(P[2], f, size); AGAIN();
    CHECK(S.bank[S.bk].f && S.bank[S.bk].f->id == 7, "banque lue");
    CHECK(truncate(P[2], 10) == 0, "fichier raccourci");
    CHECK(smp_asked(&S), "prise : l'ancienne est à libérer"); smp_load(&S, DIR); smp_poll(&S, P[0], t); CHECK(S.bank[S.bk].f && !smp_asked(&S), "rien n'est relu");
    M.hit[M.nhit++ % SMP_HITS] = 0u | 127u << 8; put_voice(t); smp_poll(&S, P[0], t); smp_render(&S, buf, 4800);
    CHECK(S.act == 1 && fabs(peak(buf, 4800) - full()) < .01 * full(), "fichier de la banque raccourci après sa lecture : sans effet");
    /* bank 0, puis la même de nouveau, avec le fil de lecture entre les deux ou non */
    for (i = 0; i < 2; i++) {
        M.bank = 0; put_voice(t); smp_poll(&S, P[0], t); smp_render(&S, buf, 4800); CHECK(!S.act && !S.bank[S.bk].f, "banque 0 : rendue");
        if (i) { smp_load(&S, DIR); CHECK(banks() == 0, "banque 0 : mémoire libérée"); }
        put_file(P[2], f, size); M.bank = 7; put_voice(t); smp_poll(&S, P[0], t); smp_load(&S, DIR); smp_poll(&S, P[0], t);
        CHECK(S.bank[S.bk].f && S.bank[S.bk].f->id == 7, "la même de nouveau : relue"); smp_load(&S, DIR); CHECK(banks() == 1, "une seule : %d", banks());
    }
    t += 2 * SEC; smp_poll(&S, P[0], t); smp_render(&S, buf, 4800);
    CHECK(!S.live && !S.act && S.lost, "sans signe de vie : silence");
    put_voice(t); smp_poll(&S, P[0], t); smp_render(&S, buf, 4800); CHECK(S.live && !S.act, "signe de vie revenu : aucune vieille frappe");
    unlink(P[0]); t += SEC / 5; smp_poll(&S, P[0], t); CHECK(S.fd < 0 && !S.live, "fichier retiré : arrêté");
    CHECK(symlink("/etc/hostname", P[0]) == 0, "lien"); t += SEC / 5; smp_poll(&S, P[0], t); CHECK(S.fd < 0, "lien refusé"); unlink(P[0]);
    CHECK(mkfifo(P[0], 0600) == 0, "tube"); t += SEC / 5; smp_poll(&S, P[0], t); CHECK(S.fd < 0, "tube refusé");
    for (i = 0; i < 3; i++) unlink(P[i]);
    rmdir(DIR);
    free(f);
    for (i = 0; i < 3; i++) if (S.bank[i].f) munmap(S.bank[i].f, S.bank[i].size);
    memset(S.bank, 0, sizeof S.bank);
}
#endif

#ifndef SMP_NO_FILE
#include <pthread.h>
static int finished;
static void *loader(void *a) { (void)a; while (!__atomic_load_n(&finished, __ATOMIC_ACQUIRE)) smp_load(&S, DIR); return NULL; }

/* Les deux fils pour de bon, 200 changements de banque : jamais plus de deux, aucune lecture d'une banque libérée (à lancer aussi avec -fsanitize=address ou thread). */
static void threads(void)
{
    static smp_bankf_t *f[3];
    static size_t size;
    const struct timespec ms = { 0, 300000 };
    pthread_t th;
    int i, k, got = 0;
    begin(48000);
    for (i = 0; i < 3; i++) free(S.bank[i].f);
    smp_init(&S, 48000);
    snprintf(DIR, sizeof DIR, "/tmp/sampler-%ld/", (long)getpid());
    if (mkdir(DIR, 0700)) { bad++; perror(DIR); return; }
    for (i = 0; i < 3; i++) { static const char *const NAME[3] = { "voice", "song", "bank" }; snprintf(P[i], sizeof P[i], "%s%s", DIR, NAME[i]); f[i] = bank(20 + (uint32_t)i, &size); }
    put_file(P[1], &G, sizeof G); T = 500 * SEC;
    if (pthread_create(&th, NULL, loader, NULL)) { bad++; puts("fil impossible"); return; }
    for (k = 0; k < 200; k++) {
        const uint32_t want = k % 4 == 3 ? 0 : 20 + (uint32_t)k % 3;
        if (want) put_file(P[2], f[want - 20], size);
        M.bank = want; put_voice(T);
        for (i = 0; i < 400; i++) {
            const smp_bankf_t *b;
            M.hit[M.nhit++ % SMP_HITS] = (uint32_t)(k + i) % 5 | 127u << 8; put_voice(T);
            smp_poll(&S, P[0], T); smp_render(&S, buf, 128); T += 2666667;
            b = S.bank[S.bk].f;
            if (i > 20 && (want ? b && b->id == want : !b)) { got++; break; }
            nanosleep(&ms, NULL);
        }
    }
    __atomic_store_n(&finished, 1, __ATOMIC_RELEASE); pthread_join(th, NULL);
    CHECK(got == 200, "deux fils : %d changements de banque sur 200", got);
    smp_load(&S, DIR); CHECK(banks() <= 1, "deux fils : %d banque à la fin", banks());
    for (i = 0; i < 3; i++) { unlink(P[i]); free(f[i]); smp_drop(&S.bank[i]); }
    rmdir(DIR);
}
#endif

int main(int argc, char **argv)
{
    static const double FS[] = { 44100, 48000, 96000, 192000 };
    int i;
    if (argc > 1 && !strcmp(argv[1], "charge")) {
        cost(96000, 128); cost(96000, 256); cost(48000, 128);
        return bad != 0;
    }
    if (argc > 2 && !strcmp(argv[1], "banque")) {
        real(argv[2]);
        printf("%d contrôles, %d échec(s)\n", count, bad);
        return bad != 0;
    }
#ifndef SMP_NO_FILE
    if (argc > 1 && !strcmp(argv[1], "fils")) {
        files();
        threads();
        printf("%d contrôles, %d échec(s)\n", count, bad);
        return bad != 0;
    }
#endif
    for (i = 0; i < 4; i++) { sounds(FS[i]); groups(FS[i]); sequencer(FS[i]); }
    pads();
    stuck();
    memory();
    trust();
    cost(48000, 256);
    cost(96000, 256);
#ifndef SMP_NO_FILE
    files();
    threads();
#endif
    printf("%d contrôles, %d échec(s)\n", count, bad);
    return bad != 0;
}
