/*
 * Smoke test of the FLake C API (include/flake.h): checks that the header
 * matches the library, runs a few time steps of a Heiligensee-like lake and
 * checks that invalid input is rejected with the documented status codes.
 * The bit-exact comparison with the CLI is done by the Python binding tests.
 */
#include <math.h>
#include <stdio.h>
#include <string.h>

#include "flake.h"

static int failures = 0;

#define CHECK(cond)                                                          \
    do {                                                                     \
        if (!(cond)) {                                                       \
            fprintf(stderr, "%s:%d: check failed: %s\n", __FILE__, __LINE__, \
                    #cond);                                                  \
            failures++;                                                      \
        }                                                                    \
    } while (0)

struct setup {
    double forcing[FLAKE_NFORCING];
    double lake[FLAKE_NLAKE];
    int sediments;
    int nband[FLAKE_NMEDIA];
    double frac[FLAKE_NMEDIA][FLAKE_NBAND_MAX];
    double extincoef[FLAKE_NMEDIA][FLAKE_NBAND_MAX];
    double state[FLAKE_NSTATE];
};

static int step(const struct setup *s, double out[FLAKE_NSTATE],
                double diag[FLAKE_NDIAG])
{
    return flake_step(s->forcing, s->lake, s->sediments, s->nband,
                      (const double (*)[FLAKE_NBAND_MAX])s->frac,
                      (const double (*)[FLAKE_NBAND_MAX])s->extincoef,
                      s->state, out, diag);
}

static void make_setup(struct setup *s)
{
    double q_a, q_lw;
    memset(s, 0, sizeof *s);

    /* First record of examples/Heiligensee80-96/Potsdam80-96.dat */
    CHECK(flake_forcing(-0.14286 + 273.15, 5.6974 * 100.0, 1.0e5, 0.66071,
                        &q_a, &q_lw) == FLAKE_OK);
    s->forcing[FLAKE_F_I_ATM] = 17.0139;
    s->forcing[FLAKE_F_Q_LW_ATM] = q_lw;
    s->forcing[FLAKE_F_U_A] = 3.8429;
    s->forcing[FLAKE_F_T_A] = -0.14286 + 273.15;
    s->forcing[FLAKE_F_Q_A] = q_a;
    s->forcing[FLAKE_F_P_A] = 1.0e5;
    s->forcing[FLAKE_F_DMSNOWDT] = 0.0;

    s->lake[FLAKE_L_DEPTH_W] = 5.9;
    s->lake[FLAKE_L_FETCH] = 2000.0;
    s->lake[FLAKE_L_DEPTH_BS] = 5.0;
    s->lake[FLAKE_L_T_BS] = 4.0 + 273.15;
    s->lake[FLAKE_L_CORIOLIS] = flake_coriolis(51.0);
    s->lake[FLAKE_L_DEL_TIME] = 86400.0;
    s->lake[FLAKE_L_HEIGHT_U] = 10.0;
    s->lake[FLAKE_L_HEIGHT_TQ] = 2.0;
    s->sediments = 1;

    s->nband[FLAKE_WATER] = 1;
    s->frac[FLAKE_WATER][0] = 1.0;
    s->extincoef[FLAKE_WATER][0] = 1.2;
    s->nband[FLAKE_ICE] = 0;  /* opaque */
    s->nband[FLAKE_SNOW] = 0; /* opaque */

    CHECK(flake_init_state(5.9, 4.0 + 273.15, 4.0 + 273.15, 3.0, 1, 5.0,
                           4.0 + 273.15, s->state) == FLAKE_OK);
}

int main(void)
{
    struct setup s, bad;
    double out[FLAKE_NSTATE], diag[FLAKE_NDIAG], q_a, q_lw;
    int i;

    CHECK(flake_api_version() == FLAKE_API_VERSION);
    CHECK(fabs(flake_coriolis(90.0) - 2.0 * 7.292115e-5) < 1e-15);
    CHECK(flake_coriolis(0.0) == 0.0);

    make_setup(&s);
    CHECK(s.state[FLAKE_S_T_MNW] == 4.0 + 273.15);
    CHECK(s.state[FLAKE_S_C_T] == 0.5);
    CHECK(s.state[FLAKE_S_H_B1] == 5.0);

    /* First CLI output row (Heiligensee80-96, step 1), printed with 5
     * significant digits: Ts = Tm = Tb = 3.6143 C, h_ML = 5.9 m, Qw = -126.43,
     * Q_se = -29.545, Q_la = -28.076, I_w = 15.823 W m-2. */
    CHECK(step(&s, out, diag) == FLAKE_OK);
    CHECK(fabs(out[FLAKE_S_T_MNW] - 273.15 - 3.6143) < 5e-5);
    CHECK(fabs(out[FLAKE_S_T_SFC] - 273.15 - 3.6143) < 5e-5);
    CHECK(fabs(out[FLAKE_S_H_ML] - 5.9) < 1e-12);
    CHECK(fabs(diag[FLAKE_D_Q_W] + 126.43) < 5e-3);
    CHECK(fabs(diag[FLAKE_D_Q_SENS] + 29.545) < 5e-4);
    CHECK(fabs(diag[FLAKE_D_Q_LAT] + 28.076) < 5e-4);
    CHECK(fabs(diag[FLAKE_D_I_W] - 15.823) < 5e-4);
    CHECK(diag[FLAKE_D_Q_LW_ATM] == s.forcing[FLAKE_F_Q_LW_ATM]);

    /* Repeating the call gives the same result: no hidden state. */
    {
        double out2[FLAKE_NSTATE], diag2[FLAKE_NDIAG];
        CHECK(step(&s, out2, diag2) == FLAKE_OK);
        CHECK(memcmp(out, out2, sizeof out) == 0);
        CHECK(memcmp(diag, diag2, sizeof diag) == 0);
    }

    /* A few more steps stay finite. */
    for (i = 0; i < 10; i++) {
        CHECK(step(&s, out, diag) == FLAKE_OK);
        memcpy(s.state, out, sizeof out);
    }
    for (i = 0; i < FLAKE_NSTATE; i++)
        CHECK(isfinite(s.state[i]));

    /* Input validation */
#define EXPECT(code, mutation)                       \
    do {                                             \
        make_setup(&bad);                            \
        mutation;                                    \
        CHECK(step(&bad, out, diag) == (code));      \
        CHECK(out[FLAKE_S_T_MNW] == 0.0);            \
    } while (0)

    EXPECT(FLAKE_ERR_DEPTH, bad.lake[FLAKE_L_DEPTH_W] = 0.0);
    EXPECT(FLAKE_ERR_DEL_TIME, bad.lake[FLAKE_L_DEL_TIME] = -1.0);
    EXPECT(FLAKE_ERR_FETCH, bad.lake[FLAKE_L_FETCH] = 0.0);
    EXPECT(FLAKE_ERR_HEIGHT, bad.lake[FLAKE_L_HEIGHT_TQ] = 0.0);
    EXPECT(FLAKE_ERR_PRESSURE, bad.forcing[FLAKE_F_P_A] = 0.0);
    EXPECT(FLAKE_ERR_NBAND, bad.nband[FLAKE_WATER] = 0);
    EXPECT(FLAKE_ERR_NBAND, bad.nband[FLAKE_WATER] = FLAKE_NBAND_MAX + 1);
    EXPECT(FLAKE_ERR_NBAND, bad.nband[FLAKE_ICE] = -1);
    EXPECT(FLAKE_ERR_OPTICS, bad.extincoef[FLAKE_WATER][0] = 0.0);
    EXPECT(FLAKE_ERR_OPTICS, (bad.nband[FLAKE_SNOW] = 1, bad.extincoef[FLAKE_SNOW][0] = -1.0));
    EXPECT(FLAKE_ERR_SEDIMENTS, bad.lake[FLAKE_L_DEPTH_BS] = 0.0);
    EXPECT(FLAKE_ERR_STATE, bad.state[FLAKE_S_H_ICE] = -1.0);
    EXPECT(FLAKE_ERR_STATE, bad.state[FLAKE_S_T_WML] = NAN);
    EXPECT(FLAKE_ERR_FORCING, bad.forcing[FLAKE_F_T_A] = 0.0);
    EXPECT(FLAKE_ERR_FORCING, bad.forcing[FLAKE_F_I_ATM] = INFINITY);
    EXPECT(FLAKE_ERR_ARGUMENT, bad.lake[FLAKE_L_CORIOLIS] = NAN);

    /* Without sediments depth_bs is not checked. */
    make_setup(&bad);
    bad.sediments = 0;
    bad.lake[FLAKE_L_DEPTH_BS] = 0.0;
    CHECK(step(&bad, out, diag) == FLAKE_OK);

    CHECK(flake_forcing(273.15, 500.0, 0.0, 0.5, &q_a, &q_lw) == FLAKE_ERR_PRESSURE);
    CHECK(flake_forcing(273.15, 500.0, 1e5, 1.5, &q_a, &q_lw) == FLAKE_ERR_FORCING);
    CHECK(flake_forcing(273.15, -1.0, 1e5, 0.5, &q_a, &q_lw) == FLAKE_ERR_FORCING);
    CHECK(flake_init_state(0.0, 277.15, 277.15, 1.0, 0, 0.0, 0.0, out) == FLAKE_ERR_DEPTH);
    CHECK(flake_init_state(5.0, 277.15, 277.15, 6.0, 0, 0.0, 0.0, out) == FLAKE_ERR_STATE);
    CHECK(flake_init_state(5.0, 270.0, 277.15, 1.0, 0, 0.0, 0.0, out) == FLAKE_ERR_STATE);
    CHECK(flake_init_state(5.0, 277.15, 277.15, 1.0, 1, 0.0, 277.15, out) == FLAKE_ERR_SEDIMENTS);
    CHECK(flake_init_state(5.0, 277.15, 277.15, 1.0, 0, 0.0, 0.0, out) == FLAKE_OK);
    CHECK(out[FLAKE_S_H_B1] == 0.0 && out[FLAKE_S_T_B1] == 273.15);

    if (failures) {
        fprintf(stderr, "capi_smoke: %d check(s) failed\n", failures);
        return 1;
    }
    printf("capi_smoke: all checks passed\n");
    return 0;
}
