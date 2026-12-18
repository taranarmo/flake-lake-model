!==============================================================================
! FLake Standalone CLI Driver
!
! Reads namelist parameters and meteorological forcing, advances the FLake
! 1D lake model, and writes simulated temperature, mixed-layer depth,
! ice cover, and surface flux diagnostics.
!
! Exit codes:
!   0  success (also when the meteo file ends before time_step_number steps;
!      a warning is printed to stderr in that case)
!   1  usage error or namelist file not found
!   2  namelist file cannot be opened or a namelist group cannot be parsed
!   3  meteorological forcing file not found
!   4  meteorological forcing file cannot be opened
!   5  output file cannot be opened
!   6  invalid namelist parameter value(s)
!   7  meteorological forcing file cannot be parsed or contains no records
!
! Errors, warnings and notices are written to stderr; the run summary is
! written to stdout.
!==============================================================================

PROGRAM flake_cli
  USE, INTRINSIC :: iso_fortran_env, ONLY: ERROR_UNIT, IOSTAT_END
  USE data_parameters, ONLY: ireals, iintegers
  USE flake_derivedtypes
  USE flake_parameters, ONLY: tpl_T_f, tpl_rho_w_r
  USE flake_paramoptic_ref
  USE flake_albedo_ref
  USE flake_configure, ONLY: lflk_botsed_use
  USE flake, ONLY: flake_driver, flake_radflux, &
    T_snow_p_flk, T_snow_n_flk, T_ice_p_flk, T_ice_n_flk, &
    T_mnw_p_flk, T_mnw_n_flk, T_wML_p_flk, T_wML_n_flk, &
    T_bot_p_flk, T_bot_n_flk, T_B1_p_flk, T_B1_n_flk, &
    C_T_p_flk, C_T_n_flk, h_snow_p_flk, h_snow_n_flk, &
    h_ice_p_flk, h_ice_n_flk, h_ML_p_flk, h_ML_n_flk, &
    H_B1_p_flk, H_B1_n_flk, Q_snow_flk, Q_ice_flk, Q_w_flk, &
    Q_bot_flk, I_atm_flk, I_snow_flk, I_ice_flk, I_w_flk, &
    I_h_flk, I_bot_flk, I_intm_0_h_flk, I_intm_h_D_flk, &
    Q_star_flk, u_star_w_flk, w_star_sfc_flk, dMsnowdt_flk
  USE SfcFlx, ONLY: SfcFlx_lwradatm, SfcFlx_lwradwsfc, &
                    SfcFlx_spechum, SfcFlx_satwvpres, SfcFlx_rhoair, c_lwrad_emis, &
                    Q_mom_a_sf, Q_sens_a_sf, Q_lat_a_sf

  IMPLICIT NONE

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

  ! Defaults of namelist parameters that are accepted for compatibility with
  ! the original FLake namelists but are not used by this driver. Setting any
  ! of them to a different value triggers a warning.
  INTEGER, PARAMETER :: yearlength_def = 365
  INTEGER, PARAMETER :: niter_per_max_def = 1
  REAL(ireals), PARAMETER :: z_Tw_m_def = 0.0_ireals
  REAL(ireals), PARAMETER :: c_relax_c_def = 0.003_ireals
  INTEGER, PARAMETER :: nband_optic_def = 1
  REAL(ireals), PARAMETER :: frac_optic_def = 1.0_ireals

  ! Namelist parameters
  REAL(ireals) :: del_time_lk = 86400.0_ireals
  INTEGER :: time_step_number = 100
  INTEGER :: save_interval_n = 1
  REAL(ireals) :: T_wML_in = 4.0_ireals
  REAL(ireals) :: T_bot_in = 4.0_ireals
  REAL(ireals) :: h_ML_in = 3.0_ireals
  INTEGER :: yearlength = yearlength_def
  INTEGER :: niter_per_max = niter_per_max_def

  REAL(ireals) :: z_wind_m(1) = 10.0_ireals
  REAL(ireals) :: z_Taqa_m(1) = 2.0_ireals
  REAL(ireals) :: z_Tw_m(1) = z_Tw_m_def
  CHARACTER(LEN=256) :: meteofile = 'meteofile.dat'
  CHARACTER(LEN=256) :: outputfile = 'flake.rslt'
  REAL(ireals) :: p_a_pa = 101325.0_ireals   ! Surface air pressure [Pa] (IGB setup: 1.0E5)

  REAL(ireals) :: depth_w_lk = 5.0_ireals
  REAL(ireals) :: fetch_lk = 2000.0_ireals
  LOGICAL :: sediments_on = .TRUE.
  REAL(ireals) :: depth_bs_lk = 5.0_ireals
  REAL(ireals) :: T_bs_lk = 4.0_ireals
  REAL(ireals) :: latitude_lk = 52.0_ireals
  REAL(ireals) :: c_relax_c = c_relax_c_def

  INTEGER :: nband_optic = nband_optic_def
  REAL(ireals) :: frac_optic = frac_optic_def
  REAL(ireals) :: extincoef_optic = 1.0_ireals
  REAL(ireals) :: gamin = 0.0_ireals
  REAL(ireals) :: gamax = 0.0_ireals
  REAL(ireals) :: m1 = 0.0_ireals
  REAL(ireals) :: m2 = 0.0_ireals
  REAL(ireals) :: sigm = 0.0_ireals
  LOGICAL :: variablegamma = .FALSE.
  LOGICAL :: oldreplace = .FALSE.

  NAMELIST /SIMULATION_PARAMS/ del_time_lk, time_step_number, save_interval_n, &
                               T_wML_in, T_bot_in, h_ML_in, yearlength, niter_per_max
  NAMELIST /METEO/ z_wind_m, z_Taqa_m, z_Tw_m, meteofile, outputfile, p_a_pa
  NAMELIST /LAKE_PARAMS/ depth_w_lk, fetch_lk, sediments_on, depth_bs_lk, &
                         T_bs_lk, latitude_lk, c_relax_c
  NAMELIST /TRANSPARENCY/ nband_optic, frac_optic, extincoef_optic, &
                          gamin, gamax, m1, m2, sigm, variablegamma, oldreplace

  ! State and diagnostic variables
  REAL(ireals) :: T_snow, T_ice, T_mnw, T_wML, T_bot, T_B1, C_T, h_snow, h_ice, h_ML, H_B1, T_sfc
  REAL(ireals) :: T_snow_o, T_ice_o, T_mnw_o, T_wML_o, T_bot_o, T_B1_o, C_T_o, h_snow_o, h_ice_o, h_ML_o, H_B1_o, T_sfc_o
  REAL(ireals) :: alb_w, alb_i, alb_s
  TYPE(opticpar_medium) :: opt_w, opt_i, opt_s
  REAL(ireals) :: par_coriolis
  REAL(ireals), PARAMETER :: pi = 3.14159265358979323846_ireals
  REAL(ireals), PARAMETER :: omega_earth = 7.292115e-5_ireals

  ! Meteo step inputs
  INTEGER :: istep, istep_read, num_steps_done
  REAL(ireals) :: I_atm_in, T_a_c, e_a_hPa, U_a_in, cl_tot
  REAL(ireals) :: T_a_k, e_a_Pa, q_a_in, Q_lw_in, dMsnow_in
  REAL(ireals) :: sim_time_days
  REAL(ireals) :: ufr_a, ufr_w, Wconv, Qw, Q_se, Q_la, I_w_diag, Q_lwa, Q_lww, Qbot_diag
  REAL(ireals) :: rho_air

  ! CLI arguments and IO
  CHARACTER(LEN=1024) :: nml_filename, arg, nml_dir, resolved_meteofile, resolved_outputfile
  CHARACTER(LEN=1024) :: output_override
  CHARACTER(LEN=1024) :: meteo_line
  CHARACTER(LEN=512) :: errmsg
  INTEGER :: num_args, ios, slash_pos, meteo_line_no, n_invalid
  LOGICAL :: file_exists

  ! Check CLI arguments
  num_args = COMMAND_ARGUMENT_COUNT()
  nml_filename = 'flake.nml'
  output_override = ''
  IF (num_args >= 1) THEN
    CALL GET_COMMAND_ARGUMENT(1, arg)
    IF (TRIM(arg) == '-h' .OR. TRIM(arg) == '--help') THEN
      PRINT '(A)', 'FLake: Fresh-water Lake Model (1D CLI Driver)'
      PRINT '(A)', 'Usage:'
      PRINT '(A)', '  flake [namelist_file.nml [output_path]]'
      PRINT '(A)', ''
      PRINT '(A)', '  namelist_file.nml  configuration file (default: flake.nml)'
      PRINT '(A)', '  output_path        optional override of the namelist outputfile:'
      PRINT '(A)', '                     an existing directory (or a path ending in /) receives'
      PRINT '(A)', '                     a file named like outputfile; anything else is used as'
      PRINT '(A)', '                     the output file path (relative to the current directory).'
      PRINT '(A)', ''
      PRINT '(A)', 'Namelists expected in configuration file:'
      PRINT '(A)', '  &SIMULATION_PARAMS (del_time_lk, time_step_number, save_interval_n, T_wML_in, T_bot_in, h_ML_in, yearlength, niter_per_max)'
      PRINT '(A)', '  &METEO             (z_wind_m, z_Taqa_m, z_Tw_m, meteofile, outputfile, p_a_pa)'
      PRINT '(A)', '  &LAKE_PARAMS       (depth_w_lk, fetch_lk, sediments_on, depth_bs_lk, T_bs_lk, latitude_lk, c_relax_c)'
      PRINT '(A)', '  &TRANSPARENCY      (nband_optic, frac_optic, extincoef_optic, gamin, gamax, m1, m2, sigm, variablegamma, oldreplace)'
      PRINT '(A)', '  yearlength, niter_per_max, z_Tw_m, c_relax_c, nband_optic, frac_optic and'
      PRINT '(A)', '  gamin..oldreplace are accepted for compatibility but not used.'
      PRINT '(A)', ''
      PRINT '(A)', 'Exit codes: 0 ok, 1 usage/namelist not found, 2 namelist read error,'
      PRINT '(A)', '  3/4 meteo file missing/unreadable, 5 output file error,'
      PRINT '(A)', '  6 invalid parameter value, 7 meteo file parse error or empty.'
      PRINT '(A)', ''
      PRINT '(A)', 'Example:'
      PRINT '(A)', '  flake examples/Heiligensee80-96/Heiligensee80-96.nml /tmp/'
      STOP
    END IF
    nml_filename = TRIM(arg)
  END IF
  IF (num_args >= 2) CALL GET_COMMAND_ARGUMENT(2, output_override)
  IF (num_args > 2) THEN
    WRITE(ERROR_UNIT, '(A)') 'Error: too many arguments.'
    WRITE(ERROR_UNIT, '(A)') 'Run with --help for usage instructions.'
    STOP 1
  END IF

  INQUIRE(FILE=TRIM(nml_filename), EXIST=file_exists)
  IF (.NOT. file_exists) THEN
    WRITE(ERROR_UNIT, '(A, A)') 'Error: Namelist file not found: ', TRIM(nml_filename)
    WRITE(ERROR_UNIT, '(A)') 'Run with --help for usage instructions.'
    STOP 1
  END IF

  ! Extract directory prefix of namelist file if present
  nml_dir = ''
  slash_pos = INDEX(nml_filename, '/', BACK=.TRUE.)
  IF (slash_pos > 0) THEN
    nml_dir = nml_filename(1:slash_pos)
  END IF

  ! Open and read namelist. A missing group means "use defaults"; any other
  ! read error (unknown variable, bad value, ...) is fatal.
  OPEN(UNIT=10, FILE=TRIM(nml_filename), STATUS='OLD', ACTION='READ', IOSTAT=ios)
  IF (ios /= 0) THEN
    WRITE(ERROR_UNIT, '(A, A)') 'Error opening namelist file: ', TRIM(nml_filename)
    STOP 2
  END IF

  READ(10, NML=SIMULATION_PARAMS, IOSTAT=ios, IOMSG=errmsg)
  CALL check_nml_read('SIMULATION_PARAMS')
  REWIND(10)

  READ(10, NML=METEO, IOSTAT=ios, IOMSG=errmsg)
  CALL check_nml_read('METEO')
  REWIND(10)

  READ(10, NML=LAKE_PARAMS, IOSTAT=ios, IOMSG=errmsg)
  CALL check_nml_read('LAKE_PARAMS')
  REWIND(10)

  READ(10, NML=TRANSPARENCY, IOSTAT=ios, IOMSG=errmsg)
  CALL check_nml_read('TRANSPARENCY')
  CLOSE(10)

  ! Validate simulation inputs
  n_invalid = 0
  CALL require(time_step_number >= 1, 'time_step_number', REAL(time_step_number, ireals), 'must be >= 1')
  CALL require(save_interval_n >= 1, 'save_interval_n', REAL(save_interval_n, ireals), 'must be >= 1')
  CALL require(del_time_lk > 0.0_ireals, 'del_time_lk', del_time_lk, 'must be > 0')
  CALL require(T_wML_in >= 0.0_ireals, 'T_wML_in', T_wML_in, 'must be >= 0 C (initial water is liquid)')
  CALL require(T_bot_in >= 0.0_ireals, 'T_bot_in', T_bot_in, 'must be >= 0 C (initial water is liquid)')
  CALL require(depth_w_lk > 0.0_ireals, 'depth_w_lk', depth_w_lk, 'must be > 0')
  CALL require(h_ML_in >= 0.0_ireals .AND. h_ML_in <= depth_w_lk, 'h_ML_in', h_ML_in, &
               'must satisfy 0 <= h_ML_in <= depth_w_lk')
  CALL require(fetch_lk > 0.0_ireals, 'fetch_lk', fetch_lk, 'must be > 0')
  IF (sediments_on) THEN
    CALL require(depth_bs_lk > 0.0_ireals, 'depth_bs_lk', depth_bs_lk, 'must be > 0 when sediments_on')
  END IF
  CALL require(ABS(latitude_lk) <= 90.0_ireals, 'latitude_lk', latitude_lk, 'must be within [-90, 90]')
  CALL require(z_wind_m(1) > 0.0_ireals, 'z_wind_m(1)', z_wind_m(1), 'must be > 0')
  CALL require(z_Taqa_m(1) > 0.0_ireals, 'z_Taqa_m(1)', z_Taqa_m(1), 'must be > 0')
  CALL require(p_a_pa > 0.0_ireals, 'p_a_pa', p_a_pa, 'must be > 0 (air pressure in Pa)')
  CALL require(extincoef_optic > 0.0_ireals, 'extincoef_optic', extincoef_optic, 'must be > 0')
  IF (n_invalid > 0) THEN
    WRITE(ERROR_UNIT, '(A, I0, A, A)') 'Error: ', n_invalid, ' invalid parameter value(s) in ', TRIM(nml_filename)
    STOP 6
  END IF

  ! Parameters that are read for namelist compatibility but have no effect
  IF (yearlength /= yearlength_def) CALL warn_ignored('yearlength', 'not used by the CLI driver')
  IF (niter_per_max /= niter_per_max_def) CALL warn_ignored('niter_per_max', 'not used by the CLI driver')
  IF (z_Tw_m(1) /= z_Tw_m_def) CALL warn_ignored('z_Tw_m', 'water temperature measurement depth is not used')
  IF (c_relax_c /= c_relax_c_def) CALL warn_ignored('c_relax_c', &
    'FLake uses the compile-time constant c_relax_C from flake_parameters')
  IF (nband_optic /= nband_optic_def) CALL warn_ignored('nband_optic', &
    'only single-band water optics (extincoef_optic) is supported')
  IF (frac_optic /= frac_optic_def) CALL warn_ignored('frac_optic', &
    'only single-band water optics (extincoef_optic) is supported')
  IF (gamin /= 0.0_ireals .OR. gamax /= 0.0_ireals .OR. m1 /= 0.0_ireals .OR. m2 /= 0.0_ireals &
      .OR. sigm /= 0.0_ireals .OR. variablegamma .OR. oldreplace) &
    CALL warn_ignored('gamin/gamax/m1/m2/sigm/variablegamma/oldreplace', &
      'variable extinction coefficient is not implemented')

  ! Resolve paths for meteofile and outputfile
  resolved_meteofile = TRIM(meteofile)
  INQUIRE(FILE=TRIM(resolved_meteofile), EXIST=file_exists)
  IF (.NOT. file_exists .AND. LEN_TRIM(nml_dir) > 0) THEN
    resolved_meteofile = TRIM(nml_dir) // TRIM(meteofile)
    INQUIRE(FILE=TRIM(resolved_meteofile), EXIST=file_exists)
  END IF

  IF (.NOT. file_exists) THEN
    WRITE(ERROR_UNIT, '(A, A)') 'Error: Meteorological forcing file not found: ', TRIM(meteofile)
    STOP 3
  END IF

  IF (LEN_TRIM(output_override) > 0) THEN
    IF (is_directory(output_override)) THEN
      slash_pos = INDEX(outputfile, '/', BACK=.TRUE.)
      IF (output_override(LEN_TRIM(output_override):LEN_TRIM(output_override)) == '/') THEN
        resolved_outputfile = TRIM(output_override) // TRIM(outputfile(slash_pos+1:))
      ELSE
        resolved_outputfile = TRIM(output_override) // '/' // TRIM(outputfile(slash_pos+1:))
      END IF
    ELSE
      resolved_outputfile = TRIM(output_override)
    END IF
  ELSE
    resolved_outputfile = TRIM(outputfile)
    IF (LEN_TRIM(nml_dir) > 0 .AND. INDEX(resolved_outputfile, '/') == 0) THEN
      resolved_outputfile = TRIM(nml_dir) // TRIM(outputfile)
    END IF
  END IF

  ! Coriolis parameter
  par_coriolis = 2.0_ireals * omega_earth * SIN(latitude_lk * pi / 180.0_ireals)

  ! Initialize lake variables
  T_sfc  = T_wML_in + tpl_T_f
  T_wML  = T_wML_in + tpl_T_f
  T_bot  = T_bot_in + tpl_T_f
  h_ML   = h_ML_in
  C_T    = 0.5_ireals
  T_mnw  = T_wML - (1.0_ireals - h_ML/depth_w_lk) * C_T * (T_wML - T_bot)
  h_ice  = 0.0_ireals
  h_snow = 0.0_ireals
  T_ice  = tpl_T_f
  T_snow = tpl_T_f

  lflk_botsed_use = sediments_on
  IF (sediments_on) THEN
    H_B1 = depth_bs_lk
    T_B1 = T_bs_lk + tpl_T_f
  ELSE
    H_B1 = 0.0_ireals
    T_B1 = tpl_T_f
  END IF

  ! Only single-band water optics (extincoef_optic) is supported by the CLI;
  ! nband_optic and frac_optic are read from &TRANSPARENCY for namelist compatibility only.
  opt_w = opticpar_water_ref
  opt_w%extincoef_optic(1) = extincoef_optic
  ! Ice and snow optics are not configurable via the namelist; set them to the
  ! opaque defaults explicitly. flake_interface preserves caller-provided
  ! optical parameters, so uninitialized derived types must never be passed.
  opt_i = opticpar_ice_opaque
  opt_s = opticpar_snow_opaque
  ! flake_interface recomputes all three albedos on every call (water: reference
  ! value, ice/snow: Mironov-Ritter temperature-dependent formula), so these
  ! initial values only need to be defined; they are not user-configurable.
  alb_w = albedo_water_ref
  alb_i = albedo_whiteice_ref
  alb_s = albedo_whiteice_ref

  ! Open meteo forcing file
  OPEN(UNIT=20, FILE=TRIM(resolved_meteofile), STATUS='OLD', ACTION='READ', IOSTAT=ios)
  IF (ios /= 0) THEN
    WRITE(ERROR_UNIT, '(A, A)') 'Error opening meteo file: ', TRIM(resolved_meteofile)
    STOP 4
  END IF

  ! Open output result file
  OPEN(UNIT=30, FILE=TRIM(resolved_outputfile), STATUS='REPLACE', ACTION='WRITE', IOSTAT=ios)
  IF (ios /= 0) THEN
    WRITE(ERROR_UNIT, '(A, A)') 'Error opening output file: ', TRIM(resolved_outputfile)
    STOP 5
  END IF

  ! Write file headers (columns are whitespace-separated)
  WRITE(30, '(A)') 'Results from FLAKE simulations.'
  WRITE(30, '(A)') ' No        time         Ts            Tm            Tb            ufr_a         ufr_w         Wconv         Qw            Q_se          Q_la          I_w           Q_lwa         Q_lww         h_ML          C_T           H_B1          T_B1         Qbot           H_ice        H_snow        T_ice         T_snow      Extinction_Coeff'

  ! Output initial state at t = 0
  WRITE(30, '(1X, I8, 23(1X, G13.5e4))') &
    0, 0.0_ireals, &
    T_sfc - tpl_T_f, T_mnw - tpl_T_f, T_bot - tpl_T_f, &
    0.0_ireals, 0.0_ireals, 0.0_ireals, &
    0.0_ireals, 0.0_ireals, 0.0_ireals, &
    0.0_ireals, 0.0_ireals, 0.0_ireals, &
    h_ML, C_T, H_B1, T_B1 - tpl_T_f, &
    0.0_ireals, h_ice, h_snow, &
    0.0_ireals, 0.0_ireals, &
    opt_w%extincoef_optic(1)

  num_steps_done = 0
  meteo_line_no = 0

  ! Time stepping simulation loop
  DO istep = 1, time_step_number
    ! Read the next non-blank record of the meteo file
    DO
      READ(20, '(A)', IOSTAT=ios, IOMSG=errmsg) meteo_line
      IF (ios /= 0) EXIT
      meteo_line_no = meteo_line_no + 1
      IF (LEN_TRIM(meteo_line) > 0) EXIT
    END DO
    IF (ios == IOSTAT_END) THEN
      IF (num_steps_done == 0) THEN
        WRITE(ERROR_UNIT, '(A, A)') 'Error: meteo file contains no records: ', TRIM(resolved_meteofile)
        CLOSE(30)
        STOP 7
      END IF
      WRITE(ERROR_UNIT, '(A, A, A, I0, A, I0, A)') 'Warning: meteo file ', TRIM(resolved_meteofile), &
        ' ended after ', num_steps_done, ' records but time_step_number = ', time_step_number, &
        '; simulation stopped early.'
      EXIT
    ELSE IF (ios /= 0) THEN
      WRITE(ERROR_UNIT, '(A, A, A, I0, A, A)') 'Error reading meteo file ', TRIM(resolved_meteofile), &
        ' after line ', meteo_line_no, ': ', TRIM(errmsg)
      CLOSE(30)
      STOP 7
    END IF

    READ(meteo_line, *, IOSTAT=ios, IOMSG=errmsg) istep_read, I_atm_in, T_a_c, e_a_hPa, U_a_in, cl_tot
    IF (ios /= 0) THEN
      WRITE(ERROR_UNIT, '(A, A, A, I0, A)') 'Error: cannot parse meteo file ', TRIM(resolved_meteofile), &
        ', line ', meteo_line_no, ':'
      WRITE(ERROR_UNIT, '(2X, A)') TRIM(meteo_line)
      WRITE(ERROR_UNIT, '(2X, A)') 'expected 6 values: step(integer) I_atm[W/m2] T_a[C] e_a[hPa] U_a[m/s] cloud[0-1]'
      CLOSE(30)
      STOP 7
    END IF

    T_a_k   = T_a_c + tpl_T_f
    e_a_Pa  = e_a_hPa * 100.0_ireals
    q_a_in  = SfcFlx_spechum(e_a_Pa, p_a_pa)
    Q_lw_in = -SfcFlx_lwradatm(T_a_k, e_a_Pa, cl_tot, cl_tot)
    dMsnow_in = 0.0_ireals

    CALL flake_interface(dMsnow_in, I_atm_in, Q_lw_in, z_wind_m(1), z_Taqa_m(1), &
                         U_a_in, T_a_k, q_a_in, p_a_pa, &
                         depth_w_lk, fetch_lk, depth_bs_lk, T_bs_lk + tpl_T_f, par_coriolis, del_time_lk, &
                         T_snow, T_ice, T_mnw, T_wML, T_bot, T_B1, &
                         C_T, h_snow, h_ice, h_ML, H_B1, T_sfc, &
                         alb_w, alb_i, alb_s, opt_w, opt_i, opt_s, &
                         T_snow_o, T_ice_o, T_mnw_o, T_wML_o, T_bot_o, T_B1_o, &
                         C_T_o, h_snow_o, h_ice_o, h_ML_o, H_B1_o, T_sfc_o)

    ! Diagnostics: reuse surface fluxes stored in SfcFlx by flake_interface's
    ! call to SfcFlx_momsenlat (computed with previous-step T_sfc and h_ice).
    ! Air density at the surface matches SfcFlx_momsenlat (saturation specific
    ! humidity at T_sfc, then SfcFlx_rhoair(T_s, q_s, p_a_pa)). Do not use
    ! u_star_a_sf directly for ufr_a because it stores u_star_st rather than
    ! SQRT(-Q_mom / rho_air) when molecular or convective limits apply.
    rho_air = SfcFlx_rhoair(T_sfc, &
                            SfcFlx_spechum(SfcFlx_satwvpres(T_sfc, h_ice), p_a_pa), &
                            p_a_pa)
    ufr_a   = SQRT(MAX(0.0_ireals, -Q_mom_a_sf / rho_air))
    ufr_w   = u_star_w_flk
    Wconv   = w_star_sfc_flk
    Qw      = Q_w_flk
    ! Output convention: all heat fluxes positive downward (into the lake), as
    ! in the IGB FLake output, so that Qw = Q_lwa + Q_lww + Q_se + Q_la over
    ! open water. SfcFlx stores sensible/latent fluxes positive upward.
    Q_se    = -Q_sens_a_sf
    Q_la    = -Q_lat_a_sf
    I_w_diag = I_w_flk
    Q_lwa   = Q_lw_in
    Q_lww   = -SfcFlx_lwradwsfc(T_sfc)
    Qbot_diag = Q_bot_flk

    ! Update state for next step
    T_snow = T_snow_o
    T_ice  = T_ice_o
    T_mnw  = T_mnw_o
    T_wML  = T_wML_o
    T_bot  = T_bot_o
    T_B1   = T_B1_o
    C_T    = C_T_o
    h_snow = h_snow_o
    h_ice  = h_ice_o
    h_ML   = h_ML_o
    H_B1   = H_B1_o
    T_sfc  = T_sfc_o

    num_steps_done = num_steps_done + 1
    sim_time_days = REAL(istep, KIND=ireals) * del_time_lk / 86400.0_ireals

    IF (MOD(istep, save_interval_n) == 0) THEN
      WRITE(30, '(1X, I8, 23(1X, G13.5e4))') &
        istep, sim_time_days, &
        T_sfc - tpl_T_f, T_mnw - tpl_T_f, T_bot - tpl_T_f, &
        ufr_a, ufr_w, Wconv, &
        Qw, Q_se, Q_la, &
        I_w_diag, Q_lwa, Q_lww, &
        h_ML, C_T, H_B1, T_B1 - tpl_T_f, &
        Qbot_diag, h_ice, h_snow, &
        T_ice - tpl_T_f, T_snow - tpl_T_f, &
        opt_w%extincoef_optic(1)
    END IF
  END DO

  CLOSE(20)
  CLOSE(30)

  WRITE(*, '(" End of calculation, number of time steps: ", F10.0)') REAL(num_steps_done, KIND=ireals)
  WRITE(*, '(" Results are written to:  ", A)') TRIM(resolved_outputfile)

CONTAINS

  ! Handle the IOSTAT of a namelist group read: a missing group (end of file)
  ! falls back to defaults, any other error aborts with the compiler message.
  SUBROUTINE check_nml_read(group)
    CHARACTER(LEN=*), INTENT(IN) :: group
    IF (ios == IOSTAT_END) THEN
      WRITE(ERROR_UNIT, '(A, A, A)') 'Notice: &', group, ' namelist not found, using defaults'
    ELSE IF (ios /= 0) THEN
      WRITE(ERROR_UNIT, '(A, A, A, A)') 'Error: cannot read &', group, ' namelist in ', TRIM(nml_filename)
      WRITE(ERROR_UNIT, '(2X, A)') TRIM(errmsg)
      STOP 2
    END IF
  END SUBROUTINE check_nml_read

  ! Report an invalid parameter value (counted in n_invalid) when ok is false.
  SUBROUTINE require(ok, name, val, rule)
    LOGICAL, INTENT(IN) :: ok
    CHARACTER(LEN=*), INTENT(IN) :: name, rule
    REAL(ireals), INTENT(IN) :: val
    IF (.NOT. ok) THEN
      WRITE(ERROR_UNIT, '(A, A, A, G0.6, A, A)') 'Error: invalid ', name, ' = ', val, ': ', rule
      n_invalid = n_invalid + 1
    END IF
  END SUBROUTINE require

  SUBROUTINE warn_ignored(name, reason)
    CHARACTER(LEN=*), INTENT(IN) :: name, reason
    WRITE(ERROR_UNIT, '(A, A, A, A, A)') 'Warning: ', name, ' is set to a non-default value but ignored (', &
      reason, ')'
  END SUBROUTINE warn_ignored

  ! True if path ends with '/' or names an existing directory.
  LOGICAL FUNCTION is_directory(path)
    CHARACTER(LEN=*), INTENT(IN) :: path
    INTEGER :: n
    n = LEN_TRIM(path)
    is_directory = .FALSE.
    IF (n == 0) RETURN
    IF (path(n:n) == '/') THEN
      is_directory = .TRUE.
      RETURN
    END IF
    ! "<dir>/." exists only if <dir> is a directory
    INQUIRE(FILE=path(1:n) // '/.', EXIST=is_directory)
  END FUNCTION is_directory

END PROGRAM flake_cli
