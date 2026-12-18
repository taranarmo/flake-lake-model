!==============================================================================
! FLake C API
!
! C-callable wrapper around flake_interface (src/src_flake_interface_1D.f90).
! The C declarations, array layouts, index constants and units are documented
! in include/flake.h; keep the two files in sync.
!
! This is a driver, like app/flake_cli.f90: it contains no physics and does not
! change flake_interface, whose (non-BIND(C)) signature and symbol are kept for
! the WebAssembly engine. Only interoperable types (c_int, c_double and
! fixed-size arrays of them) cross the C boundary; the compiler-dependent
! opticpar_medium layout stays on the Fortran side.
!
! flake_step reproduces one time step of the CLI driver exactly: the same
! flake_interface call, and the same diagnostics as the CLI output columns.
! flake_forcing reproduces the CLI's derived forcing (specific humidity and
! incoming long-wave radiation), flake_coriolis its Coriolis parameter.
!
! FLake keeps its working variables in module variables, so these routines are
! not thread-safe. Every call takes the complete lake state from its arguments,
! so several lakes can be advanced alternately from one thread.
!==============================================================================

MODULE flake_capi
  USE, INTRINSIC :: iso_c_binding, ONLY: c_int, c_double
  USE, INTRINSIC :: ieee_arithmetic, ONLY: ieee_is_finite
  USE data_parameters, ONLY: ireals, iintegers
  USE flake_derivedtypes, ONLY: opticpar_medium, nband_optic_max
  USE flake_paramoptic_ref, ONLY: opticpar_ice_opaque, opticpar_snow_opaque
  USE flake_parameters, ONLY: tpl_T_f
  USE flake_configure, ONLY: lflk_botsed_use
  USE flake, ONLY: Q_snow_flk, Q_ice_flk, Q_w_flk, Q_bot_flk, I_w_flk, I_h_flk, I_bot_flk, &
                   u_star_w_flk, w_star_sfc_flk
  USE SfcFlx, ONLY: SfcFlx_lwradatm, SfcFlx_lwradwsfc, SfcFlx_spechum, SfcFlx_satwvpres, &
                    SfcFlx_rhoair, Q_mom_a_sf, Q_sens_a_sf, Q_lat_a_sf

  IMPLICIT NONE
  PRIVATE
  PUBLIC :: flake_api_version_c, flake_init_state_c, flake_step_c, flake_forcing_c, &
            flake_coriolis_c

  ! Keep in sync with include/flake.h
  INTEGER(c_int), PARAMETER :: api_version = 1

  INTEGER, PARAMETER :: nforcing = 7, nlake = 8, nstate = 12, ndiag = 16

  ! Status codes (FLAKE_OK, FLAKE_ERR_*)
  INTEGER(c_int), PARAMETER :: st_ok = 0, st_depth = 1, st_del_time = 2, st_fetch = 3, &
                               st_height = 4, st_pressure = 5, st_nband = 6, st_optics = 7, &
                               st_sediments = 8, st_state = 9, st_forcing = 10, st_argument = 11

  ! Same constants as app/flake_cli.f90
  REAL(ireals), PARAMETER :: pi = 3.14159265358979323846_ireals
  REAL(ireals), PARAMETER :: omega_earth = 7.292115e-5_ireals

  INTERFACE
    SUBROUTINE flake_interface(dMsnowdt_in, I_atm_in, Q_atm_lw_in, height_u_in, height_tq_in, &
                               U_a_in, T_a_in, q_a_in, P_a_in, &
                               depth_w, fetch, depth_bs, T_bs, par_Coriolis, del_time, &
                               T_snow_in, T_ice_in, T_mnw_in, T_wML_in, T_bot_in, T_B1_in, &
                               C_T_in, h_snow_in, h_ice_in, h_ML_in, H_B1_in, T_sfc_p, &
                               albedo_water, albedo_ice, albedo_snow, &
                               opticpar_water, opticpar_ice, opticpar_snow, &
                               T_snow_out, T_ice_out, T_mnw_out, T_wML_out, T_bot_out, T_B1_out, &
                               C_T_out, h_snow_out, h_ice_out, h_ML_out, H_B1_out, T_sfc_n)
      USE data_parameters, ONLY: ireals
      USE flake_derivedtypes, ONLY: opticpar_medium
      REAL(ireals), INTENT(IN) :: dMsnowdt_in, I_atm_in, Q_atm_lw_in, height_u_in, height_tq_in, &
                                  U_a_in, T_a_in, q_a_in, P_a_in, &
                                  depth_w, fetch, depth_bs, T_bs, par_Coriolis, del_time, &
                                  T_snow_in, T_ice_in, T_mnw_in, T_wML_in, T_bot_in, T_B1_in, &
                                  C_T_in, h_snow_in, h_ice_in, h_ML_in, H_B1_in, T_sfc_p
      REAL(ireals), INTENT(INOUT) :: albedo_water, albedo_ice, albedo_snow
      TYPE(opticpar_medium), INTENT(INOUT) :: opticpar_water, opticpar_ice, opticpar_snow
      REAL(ireals), INTENT(OUT) :: T_snow_out, T_ice_out, T_mnw_out, T_wML_out, T_bot_out, T_B1_out, &
                                   C_T_out, h_snow_out, h_ice_out, h_ML_out, H_B1_out, T_sfc_n
    END SUBROUTINE flake_interface
  END INTERFACE

CONTAINS

  !----------------------------------------------------------------------------
  ! int flake_api_version(void)
  !----------------------------------------------------------------------------
  FUNCTION flake_api_version_c() RESULT(version) BIND(C, name='flake_api_version')
    INTEGER(c_int) :: version
    version = api_version
  END FUNCTION flake_api_version_c

  !----------------------------------------------------------------------------
  ! double flake_coriolis(double latitude_deg)
  ! Coriolis parameter [s-1], computed as by the CLI.
  !----------------------------------------------------------------------------
  FUNCTION flake_coriolis_c(latitude_deg) RESULT(f) BIND(C, name='flake_coriolis')
    REAL(c_double), VALUE :: latitude_deg
    REAL(c_double) :: f
    REAL(ireals) :: lat
    lat = REAL(latitude_deg, ireals)
    f = REAL(2.0_ireals * omega_earth * SIN(lat * pi / 180.0_ireals), c_double)
  END FUNCTION flake_coriolis_c

  !----------------------------------------------------------------------------
  ! int flake_init_state(double depth_w, double T_wML, double T_bot, double h_ML,
  !                      int sediments, double depth_bs, double T_bs,
  !                      double state[12])
  ! Initial state as set up by the CLI: no ice or snow, C_T = 0.5, surface
  ! temperature = mixed-layer temperature, T_mnw from the two-layer profile.
  !----------------------------------------------------------------------------
  FUNCTION flake_init_state_c(depth_w, T_wML, T_bot, h_ML, sediments, depth_bs, T_bs, state) &
      RESULT(status) BIND(C, name='flake_init_state')
    REAL(c_double), VALUE :: depth_w, T_wML, T_bot, h_ML, depth_bs, T_bs
    INTEGER(c_int), VALUE :: sediments
    REAL(c_double), INTENT(OUT) :: state(nstate)
    INTEGER(c_int) :: status
    REAL(ireals) :: s(nstate), depth

    state = 0.0_c_double
    IF (.NOT. ieee_is_finite(depth_w) .OR. depth_w <= 0.0_c_double) THEN
      status = st_depth
      RETURN
    END IF
    IF (.NOT. (ieee_is_finite(T_wML) .AND. ieee_is_finite(T_bot) .AND. ieee_is_finite(h_ML)) &
        .OR. T_wML < tpl_T_f .OR. T_bot < tpl_T_f &
        .OR. h_ML < 0.0_c_double .OR. h_ML > depth_w) THEN
      status = st_state
      RETURN
    END IF
    IF (sediments /= 0 .AND. (.NOT. (ieee_is_finite(depth_bs) .AND. ieee_is_finite(T_bs)) &
                              .OR. depth_bs <= 0.0_c_double .OR. T_bs <= 0.0_c_double)) THEN
      status = st_sediments
      RETURN
    END IF

    depth = REAL(depth_w, ireals)
    s(12) = REAL(T_wML, ireals)                        ! T_sfc
    s(4)  = REAL(T_wML, ireals)                        ! T_wML
    s(5)  = REAL(T_bot, ireals)                        ! T_bot
    s(10) = REAL(h_ML, ireals)                         ! h_ML
    s(7)  = 0.5_ireals                                 ! C_T
    s(3)  = s(4) - (1.0_ireals - s(10)/depth) * s(7) * (s(4) - s(5))  ! T_mnw
    s(9)  = 0.0_ireals                                 ! h_ice
    s(8)  = 0.0_ireals                                 ! h_snow
    s(2)  = tpl_T_f                                    ! T_ice
    s(1)  = tpl_T_f                                    ! T_snow
    IF (sediments /= 0) THEN
      s(11) = REAL(depth_bs, ireals)                   ! H_B1
      s(6)  = REAL(T_bs, ireals)                       ! T_B1
    ELSE
      s(11) = 0.0_ireals
      s(6)  = tpl_T_f
    END IF
    state = REAL(s, c_double)
    status = st_ok
  END FUNCTION flake_init_state_c

  !----------------------------------------------------------------------------
  ! int flake_forcing(double T_a, double e_a, double p_a, double cloud,
  !                   double *q_a, double *Q_lw_atm)
  ! Specific humidity and incoming (positive downward) long-wave radiation,
  ! computed as by the CLI (total cloud cover also used as low cloud cover).
  !----------------------------------------------------------------------------
  FUNCTION flake_forcing_c(T_a, e_a, p_a, cloud, q_a, Q_lw_atm) RESULT(status) &
      BIND(C, name='flake_forcing')
    REAL(c_double), VALUE :: T_a, e_a, p_a, cloud
    REAL(c_double), INTENT(OUT) :: q_a, Q_lw_atm
    INTEGER(c_int) :: status
    REAL(ireals) :: T_a_r, e_a_r, p_a_r, cl_r

    q_a = 0.0_c_double
    Q_lw_atm = 0.0_c_double
    IF (.NOT. ieee_is_finite(p_a) .OR. p_a <= 0.0_c_double) THEN
      status = st_pressure
      RETURN
    END IF
    IF (.NOT. (ieee_is_finite(T_a) .AND. ieee_is_finite(e_a) .AND. ieee_is_finite(cloud)) &
        .OR. T_a <= 0.0_c_double .OR. e_a < 0.0_c_double &
        .OR. cloud < 0.0_c_double .OR. cloud > 1.0_c_double) THEN
      status = st_forcing
      RETURN
    END IF

    T_a_r = REAL(T_a, ireals)
    e_a_r = REAL(e_a, ireals)
    p_a_r = REAL(p_a, ireals)
    cl_r  = REAL(cloud, ireals)
    q_a      = REAL(SfcFlx_spechum(e_a_r, p_a_r), c_double)
    Q_lw_atm = REAL(-SfcFlx_lwradatm(T_a_r, e_a_r, cl_r, cl_r), c_double)
    status = st_ok
  END FUNCTION flake_forcing_c

  !----------------------------------------------------------------------------
  ! int flake_step(const double forcing[7], const double lake[8], int sediments,
  !                const int nband[3], const double frac[3][10],
  !                const double extincoef[3][10], const double state_in[12],
  !                double state_out[12], double diag[16])
  ! Advances the lake by one time step (see include/flake.h for the layouts).
  ! On error, state_out and diag are set to 0 and FLake is not called.
  !----------------------------------------------------------------------------
  FUNCTION flake_step_c(forcing, lake, sediments, nband, frac, extincoef, &
                        state_in, state_out, diag) RESULT(status) BIND(C, name='flake_step')
    REAL(c_double), INTENT(IN) :: forcing(nforcing), lake(nlake)
    INTEGER(c_int), VALUE :: sediments
    INTEGER(c_int), INTENT(IN) :: nband(3)
    REAL(c_double), INTENT(IN) :: frac(nband_optic_max, 3), extincoef(nband_optic_max, 3)
    REAL(c_double), INTENT(IN) :: state_in(nstate)
    REAL(c_double), INTENT(OUT) :: state_out(nstate), diag(ndiag)
    INTEGER(c_int) :: status

    TYPE(opticpar_medium) :: opt(3)
    REAL(ireals) :: f(nforcing), p(nlake), s(nstate), so(nstate)
    REAL(ireals) :: alb_w, alb_i, alb_s, rho_air
    INTEGER :: m

    state_out = 0.0_c_double
    diag = 0.0_c_double

    status = check_inputs()
    IF (status /= st_ok) RETURN

    f = REAL(forcing, ireals)
    p = REAL(lake, ireals)
    s = REAL(state_in, ireals)

    ! Optics: water (m = 1) must be given; ice and snow (m = 2, 3) are opaque
    ! unless nband(m) > 0.
    opt(2) = opticpar_ice_opaque
    opt(3) = opticpar_snow_opaque
    DO m = 1, 3
      IF (nband(m) > 0) THEN
        opt(m)%nband_optic = INT(nband(m), iintegers)
        opt(m)%frac_optic = REAL(frac(:, m), ireals)
        opt(m)%extincoef_optic = REAL(extincoef(:, m), ireals)
      END IF
    END DO
    ! flake_interface overwrites the albedos; they only need to be defined.
    alb_w = 0.0_ireals
    alb_i = 0.0_ireals
    alb_s = 0.0_ireals

    lflk_botsed_use = (sediments /= 0)

    CALL flake_interface(f(7), f(1), f(2), p(7), p(8), &
                         f(3), f(4), f(5), f(6), &
                         p(1), p(2), p(3), p(4), p(5), p(6), &
                         s(1), s(2), s(3), s(4), s(5), s(6), &
                         s(7), s(8), s(9), s(10), s(11), s(12), &
                         alb_w, alb_i, alb_s, opt(1), opt(2), opt(3), &
                         so(1), so(2), so(3), so(4), so(5), so(6), &
                         so(7), so(8), so(9), so(10), so(11), so(12))

    state_out = REAL(so, c_double)

    ! Diagnostics exactly as written by the CLI (see app/flake_cli.f90): the
    ! surface fluxes stored in SfcFlx by flake_interface were computed with the
    ! previous-step T_sfc and h_ice, so the air density is evaluated likewise.
    rho_air = SfcFlx_rhoair(s(12), SfcFlx_spechum(SfcFlx_satwvpres(s(12), s(9)), f(6)), f(6))
    diag(1)  = REAL(SQRT(MAX(0.0_ireals, -Q_mom_a_sf / rho_air)), c_double)  ! u_star_a
    diag(2)  = REAL(u_star_w_flk, c_double)
    diag(3)  = REAL(w_star_sfc_flk, c_double)
    diag(4)  = REAL(Q_w_flk, c_double)
    diag(5)  = REAL(-Q_sens_a_sf, c_double)          ! positive downward
    diag(6)  = REAL(-Q_lat_a_sf, c_double)           ! positive downward
    diag(7)  = REAL(I_w_flk, c_double)
    diag(8)  = REAL(f(2), c_double)                  ! Q_lw_atm as given
    diag(9)  = REAL(-SfcFlx_lwradwsfc(s(12)), c_double)
    diag(10) = REAL(Q_bot_flk, c_double)
    diag(11) = REAL(Q_ice_flk, c_double)
    diag(12) = REAL(Q_snow_flk, c_double)
    diag(13) = REAL(I_h_flk, c_double)
    diag(14) = REAL(I_bot_flk, c_double)
    diag(15) = REAL(alb_w, c_double)
    diag(16) = REAL(alb_i, c_double)

  CONTAINS

    ! Rejects input that would make FLake divide by zero, index past the
    ! optics arrays or produce NaN. Returns the first violated FLAKE_ERR_* code.
    INTEGER(c_int) FUNCTION check_inputs() RESULT(st)
      INTEGER :: k
      st = st_ok
      IF (.NOT. ALL(ieee_is_finite(lake))) THEN
        st = st_argument
      ELSE IF (lake(1) <= 0.0_c_double) THEN
        st = st_depth
      ELSE IF (lake(6) <= 0.0_c_double) THEN
        st = st_del_time
      ELSE IF (lake(2) <= 0.0_c_double) THEN
        st = st_fetch
      ELSE IF (lake(7) <= 0.0_c_double .OR. lake(8) <= 0.0_c_double) THEN
        st = st_height
      ELSE IF (sediments /= 0 .AND. (lake(3) <= 0.0_c_double .OR. lake(4) <= 0.0_c_double)) THEN
        st = st_sediments
      ELSE IF (.NOT. ieee_is_finite(forcing(6)) .OR. forcing(6) <= 0.0_c_double) THEN
        st = st_pressure
      ELSE IF (.NOT. ALL(ieee_is_finite(forcing)) .OR. forcing(3) < 0.0_c_double &
               .OR. forcing(4) <= 0.0_c_double .OR. forcing(5) < 0.0_c_double) THEN
        st = st_forcing
      ELSE IF (nband(1) < 1 .OR. nband(1) > nband_optic_max .OR. &
               ANY(nband(2:3) < 0) .OR. ANY(nband(2:3) > nband_optic_max)) THEN
        st = st_nband
      ELSE IF (.NOT. ALL(ieee_is_finite(state_in)) &
               .OR. ANY(state_in(1:6) <= 0.0_c_double) .OR. state_in(12) <= 0.0_c_double &
               .OR. ANY(state_in(8:11) < 0.0_c_double)) THEN
        st = st_state
      END IF
      IF (st /= st_ok) RETURN
      DO k = 1, 3
        IF (nband(k) == 0) CYCLE
        IF (.NOT. ALL(ieee_is_finite(frac(1:nband(k), k))) &
            .OR. .NOT. ALL(ieee_is_finite(extincoef(1:nband(k), k))) &
            .OR. ANY(frac(1:nband(k), k) < 0.0_c_double) &
            .OR. ANY(extincoef(1:nband(k), k) <= 0.0_c_double)) THEN
          st = st_optics
          RETURN
        END IF
      END DO
    END FUNCTION check_inputs

  END FUNCTION flake_step_c

END MODULE flake_capi
