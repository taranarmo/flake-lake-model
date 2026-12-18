/*
 * flake.h - C API of the FLake fresh-water lake model (libflake).
 *
 * Implemented in app/flake_capi.f90 as BIND(C) wrappers around the Fortran
 * routine flake_interface. Keep this header and that file in sync.
 *
 * Units are those of FLake: SI, temperatures in kelvin, heat fluxes in W m-2.
 * Heat fluxes are positive downward (into the lake), as in the CLI output.
 * Arrays are passed as plain double/int arrays whose elements are selected
 * with the index constants below.
 *
 * One flake_step call is exactly one time step of the `flake` CLI: given the
 * same inputs (see flake_init_state, flake_forcing and flake_coriolis for the
 * CLI's derived quantities), it returns the same state and the same values as
 * the CLI output columns.
 *
 * Thread safety: FLake keeps its working variables in Fortran module
 * variables, so the library must not be called from several threads at once.
 * The lake state is passed in and out completely on every call, so several
 * lakes can be advanced alternately from one thread.
 */
#ifndef FLAKE_H
#define FLAKE_H

#ifdef __cplusplus
extern "C" {
#endif

/* Version of this API; flake_api_version() returns the library's value. */
#define FLAKE_API_VERSION 1

/* Maximum number of wave-length bands in the optical parameters
 * (nband_optic_max in src/flake_derivedtypes.f90). */
#define FLAKE_NBAND_MAX 10

/* Status codes returned by flake_init_state, flake_forcing and flake_step.
 * On error the output arrays are set to 0 and FLake is not called. */
enum flake_status {
    FLAKE_OK            = 0,
    FLAKE_ERR_DEPTH     = 1,  /* depth_w <= 0                                  */
    FLAKE_ERR_DEL_TIME  = 2,  /* del_time <= 0                                 */
    FLAKE_ERR_FETCH     = 3,  /* fetch <= 0                                    */
    FLAKE_ERR_HEIGHT    = 4,  /* height_u <= 0 or height_tq <= 0               */
    FLAKE_ERR_PRESSURE  = 5,  /* air pressure <= 0 or not finite               */
    FLAKE_ERR_NBAND     = 6,  /* water nband outside 1..FLAKE_NBAND_MAX, or
                                 ice/snow nband outside 0..FLAKE_NBAND_MAX      */
    FLAKE_ERR_OPTICS    = 7,  /* a used band has extincoef <= 0 or frac < 0,
                                 or a value is not finite. FLake divides by the
                                 water extinction coefficient
                                 (src/flake_driver.incf)                        */
    FLAKE_ERR_SEDIMENTS = 8,  /* sediments on and depth_bs <= 0 or T_bs <= 0    */
    FLAKE_ERR_STATE     = 9,  /* state not finite, a temperature <= 0 K, or a
                                 negative thickness; flake_init_state: h_ML
                                 outside [0, depth_w] or water below freezing  */
    FLAKE_ERR_FORCING   = 10, /* forcing not finite, T_a <= 0 K, U_a < 0,
                                 q_a < 0; flake_forcing: e_a < 0 or cloud
                                 outside [0, 1]                                */
    FLAKE_ERR_ARGUMENT  = 11  /* any other invalid argument (e.g. a lake
                                 parameter that is not finite)                 */
};

/* Atmospheric forcing, forcing[FLAKE_NFORCING] */
enum flake_forcing_index {
    FLAKE_F_I_ATM     = 0, /* incident solar radiation (no albedo applied) [W m-2] */
    FLAKE_F_Q_LW_ATM  = 1, /* long-wave radiation from the atmosphere, positive
                              downward [W m-2] (see flake_forcing)             */
    FLAKE_F_U_A       = 2, /* wind speed at height_u [m s-1]                   */
    FLAKE_F_T_A       = 3, /* air temperature at height_tq [K]                 */
    FLAKE_F_Q_A       = 4, /* specific humidity at height_tq [kg kg-1]          */
    FLAKE_F_P_A       = 5, /* surface air pressure [Pa]                         */
    FLAKE_F_DMSNOWDT  = 6, /* snow accumulation rate [kg m-2 s-1] (CLI: 0)      */
    FLAKE_NFORCING    = 7
};

/* Lake and site parameters, lake[FLAKE_NLAKE] */
enum flake_lake_index {
    FLAKE_L_DEPTH_W   = 0, /* lake depth [m]                                    */
    FLAKE_L_FETCH     = 1, /* typical wind fetch [m]                            */
    FLAKE_L_DEPTH_BS  = 2, /* depth of the thermally active sediment layer [m]  */
    FLAKE_L_T_BS      = 3, /* temperature at the outer edge of that layer [K]   */
    FLAKE_L_CORIOLIS  = 4, /* Coriolis parameter [s-1] (see flake_coriolis)      */
    FLAKE_L_DEL_TIME  = 5, /* time step [s]                                     */
    FLAKE_L_HEIGHT_U  = 6, /* height of the wind measurement [m]                */
    FLAKE_L_HEIGHT_TQ = 7, /* height of the temperature/humidity measurement [m] */
    FLAKE_NLAKE       = 8
};

/* Lake state, state_in[FLAKE_NSTATE] / state_out[FLAKE_NSTATE]
 * (the prognostic variables of flake_interface, in its order) */
enum flake_state_index {
    FLAKE_S_T_SNOW = 0,  /* temperature at the air-snow interface [K]           */
    FLAKE_S_T_ICE  = 1,  /* temperature at the snow-ice or air-ice interface [K] */
    FLAKE_S_T_MNW  = 2,  /* mean temperature of the water column [K]            */
    FLAKE_S_T_WML  = 3,  /* mixed-layer temperature [K]                         */
    FLAKE_S_T_BOT  = 4,  /* temperature at the water-sediment interface [K]     */
    FLAKE_S_T_B1   = 5,  /* temperature at the bottom of the upper sediment
                            layer [K]                                          */
    FLAKE_S_C_T    = 6,  /* thermocline shape factor [-]                        */
    FLAKE_S_H_SNOW = 7,  /* snow thickness [m]                                  */
    FLAKE_S_H_ICE  = 8,  /* ice thickness [m]                                   */
    FLAKE_S_H_ML   = 9,  /* mixed-layer thickness [m]                           */
    FLAKE_S_H_B1   = 10, /* thickness of the upper sediment layer [m]           */
    FLAKE_S_T_SFC  = 11, /* surface temperature [K] (ice/snow surface under ice) */
    FLAKE_NSTATE   = 12
};

/* Diagnostics of the step, diag[FLAKE_NDIAG]. Indices 0..9 are the CLI output
 * columns ufr_a, ufr_w, Wconv, Qw, Q_se, Q_la, I_w, Q_lwa, Q_lww, Qbot.
 * Surface fluxes are computed from the state at the start of the step. */
enum flake_diag_index {
    FLAKE_D_U_STAR_A  = 0,  /* friction velocity in the air [m s-1]             */
    FLAKE_D_U_STAR_W  = 1,  /* friction velocity in the water [m s-1]           */
    FLAKE_D_W_STAR    = 2,  /* convective velocity scale [m s-1]                */
    FLAKE_D_Q_W       = 3,  /* heat flux through the ice-water or air-water
                               interface [W m-2]                               */
    FLAKE_D_Q_SENS    = 4,  /* sensible heat flux [W m-2]                       */
    FLAKE_D_Q_LAT     = 5,  /* latent heat flux [W m-2]                         */
    FLAKE_D_I_W       = 6,  /* solar radiation into the water [W m-2]           */
    FLAKE_D_Q_LW_ATM  = 7,  /* atmospheric long-wave radiation (= forcing) [W m-2] */
    FLAKE_D_Q_LW_SFC  = 8,  /* long-wave radiation of the surface [W m-2]       */
    FLAKE_D_Q_BOT     = 9,  /* heat flux through the water-sediment interface [W m-2] */
    FLAKE_D_Q_ICE     = 10, /* heat flux through the snow-ice or air-ice
                               interface [W m-2]                               */
    FLAKE_D_Q_SNOW    = 11, /* heat flux through the air-snow interface [W m-2] */
    FLAKE_D_I_H       = 12, /* solar radiation at the mixed-layer base [W m-2]  */
    FLAKE_D_I_BOT     = 13, /* solar radiation at the lake bottom [W m-2]       */
    FLAKE_D_ALBEDO_W  = 14, /* water albedo used [-]                            */
    FLAKE_D_ALBEDO_I  = 15, /* ice (and snow) albedo used [-]                   */
    FLAKE_NDIAG       = 16
};

/* Media of the optical parameters (first index of frac/extincoef). */
enum flake_medium {
    FLAKE_WATER = 0,
    FLAKE_ICE   = 1,
    FLAKE_SNOW  = 2,
    FLAKE_NMEDIA = 3
};

/* Returns FLAKE_API_VERSION of the library. */
int flake_api_version(void);

/* Coriolis parameter 2 * Omega * sin(latitude) [s-1], as computed by the CLI.
 * latitude_deg: geographical latitude [degrees north]. */
double flake_coriolis(double latitude_deg);

/* Derived atmospheric forcing, as computed by the CLI from its meteo file:
 *   T_a   air temperature [K]
 *   e_a   water vapour pressure [Pa]
 *   p_a   surface air pressure [Pa]
 *   cloud total cloud cover [0..1] (also used as the low cloud cover)
 * Outputs:
 *   *q_a      specific humidity [kg kg-1] (SfcFlx_spechum)
 *   *Q_lw_atm long-wave radiation from the atmosphere, positive downward
 *             [W m-2] (-SfcFlx_lwradatm)
 * Returns FLAKE_OK, FLAKE_ERR_PRESSURE or FLAKE_ERR_FORCING. */
int flake_forcing(double T_a, double e_a, double p_a, double cloud,
                  double *q_a, double *Q_lw_atm);

/* Initial state as set up by the CLI: no ice or snow (T_ice = T_snow =
 * 273.15 K), C_T = 0.5, T_sfc = T_wML and
 *   T_mnw = T_wML - (1 - h_ML/depth_w) * C_T * (T_wML - T_bot).
 * With sediments (sediments != 0) H_B1 = depth_bs and T_B1 = T_bs,
 * otherwise H_B1 = 0 and T_B1 = 273.15 K.
 *   depth_w [m], T_wML [K], T_bot [K], h_ML [m] (0 <= h_ML <= depth_w),
 *   depth_bs [m], T_bs [K]; state[FLAKE_NSTATE] receives the state.
 * Returns FLAKE_OK, FLAKE_ERR_DEPTH, FLAKE_ERR_STATE or FLAKE_ERR_SEDIMENTS. */
int flake_init_state(double depth_w, double T_wML, double T_bot, double h_ML,
                     int sediments, double depth_bs, double T_bs,
                     double state[FLAKE_NSTATE]);

/* Advances the lake by one time step of lake[FLAKE_L_DEL_TIME] seconds.
 *   forcing   [FLAKE_NFORCING]  see enum flake_forcing_index
 *   lake      [FLAKE_NLAKE]     see enum flake_lake_index
 *   sediments                   nonzero: bottom-sediment scheme on
 *                               (lflk_botsed_use, set on every call)
 *   nband     [FLAKE_NMEDIA]    number of bands per medium; water: 1..10,
 *                               ice and snow: 0 (opaque, the FLake default)
 *                               or 1..10
 *   frac      [FLAKE_NMEDIA][FLAKE_NBAND_MAX]  fraction of the solar flux in
 *                               each band [-] (bands beyond nband are ignored)
 *   extincoef [FLAKE_NMEDIA][FLAKE_NBAND_MAX]  extinction coefficient of each
 *                               band [m-1], > 0. FLake uses the first water
 *                               band as the typical extinction coefficient.
 *   state_in  [FLAKE_NSTATE]    state at the start of the step
 *   state_out [FLAKE_NSTATE]    state at the end of the step (may not alias
 *                               state_in)
 *   diag      [FLAKE_NDIAG]     diagnostics of the step
 * The albedos are computed by flake_interface (water: reference value; ice
 * and snow: Mironov-Ritter temperature-dependent formula) and returned in diag.
 * Returns FLAKE_OK or a FLAKE_ERR_* code. */
int flake_step(const double forcing[FLAKE_NFORCING],
               const double lake[FLAKE_NLAKE],
               int sediments,
               const int nband[FLAKE_NMEDIA],
               const double frac[FLAKE_NMEDIA][FLAKE_NBAND_MAX],
               const double extincoef[FLAKE_NMEDIA][FLAKE_NBAND_MAX],
               const double state_in[FLAKE_NSTATE],
               double state_out[FLAKE_NSTATE],
               double diag[FLAKE_NDIAG]);

#ifdef __cplusplus
}
#endif

#endif /* FLAKE_H */
