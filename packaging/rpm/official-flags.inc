# Match the observable Rocky 8.8 vendor compiler and MoM linkage profile.
# Embed these settings in the SRPM so rebuilding needs no external macros.
unset CFLAGS CXXFLAGS CPPFLAGS LDFLAGS
export CFLAGS="-g -O2" CXXFLAGS="-g -O2"
export ac_cv_lib_numa_mbind=no ac_cv_lib_udev_udev_new=no ac_cv_lib_pciaccess_pci_system_init=no
