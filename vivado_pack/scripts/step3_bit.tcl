# step3_bit.tcl - bitstream + VIO probes file.
# Needs build/post_route.dcp from step2_impl.tcl.
# Writes: build/top_board.bit (program the FPGA with this), build/top_board.ltx (load in Hardware Manager)

set pack  [file normalize [file join [file dirname [info script]] ..]]
set build [file join $pack build]

open_checkpoint [file join $build post_route.dcp]
write_bitstream    -force [file join $build top_board.bit]
write_debug_probes -force [file join $build top_board.ltx]
puts "STEP 3 DONE: [file join $build top_board.bit] and [file join $build top_board.ltx]"
