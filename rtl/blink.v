// blink.v
// Week 5, Task A - proves the Vivado flow works end to end on the
// ZedBoard, before any real accelerator work is built on top of it.
//
// Toggles one LED roughly twice a second using the onboard 100 MHz clock.

module blink (
    input  wire clk,       // 100 MHz onboard oscillator, pin Y9
    output reg  led = 0    // drives LD0, pin T22
);

    reg [26:0] cnt = 0;    // counts clock edges up to 50,000,000

    always @(posedge clk) begin
        cnt <= cnt + 1;
        if (cnt == 27'd50_000_000) begin   // 0.5 s at 100 MHz
            cnt <= 0;
            led <= ~led;
        end
    end

endmodule
