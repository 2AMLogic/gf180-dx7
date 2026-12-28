// Mode-0 pad timing at f_core/4 and f_core/8. Sweep SCK across one
// 10 ns reference period, including launches on either reference edge.
`timescale 1ns/1ps
module tb_mode0_phase;
    reg clk = 0, rst_n = 0, cs_n = 1, sck = 0, mosi = 0;
    wire miso;
    always #5 clk = !clk;

    synth_top dut(.ref_clk(clk), .rst_n(rst_n), .spi_cs_n(cs_n),
                  .spi_sck(sck), .spi_mosi(mosi), .spi_miso(miso),
                  .i2s_bclk(), .i2s_lrclk(), .i2s_d());

    integer half_period, phase;
    task transfer(input integer bits, input [79:0] tx, input [79:0] expected);
        integer i;
        reg before_rise;
        begin
            @(negedge clk);
            #(phase);
            cs_n = 0;
            for (i = 79; i >= 80 - bits; i = i - 1) begin
                mosi = tx[i];
                #(half_period - 1);
                before_rise = miso;
                #1;
                sck = 1;
                if (before_rise !== expected[i] || miso !== expected[i])
                    $fatal(1, "half=%0d phase=%0d clock=%0d expected=%b before=%b rise=%b",
                           half_period, phase, 80-i, expected[i], before_rise, miso);
                #(half_period);
                sck = 0;
            end
            cs_n = 1;
            repeat (4) @(negedge clk);
        end
    endtask

    initial begin
        for (half_period = 20; half_period <= 40; half_period = half_period + 20)
            for (phase = 0; phase < 10; phase = phase + 1) begin
                rst_n = 0;
                repeat (5) @(negedge clk);
                rst_n = 1;
                repeat (5) @(negedge clk);
                transfer(32, 0, 0); // reset canary
                transfer(32, 0, {32'hd7110000, 48'b0}); // FRESH
                transfer(80, {16'h8110, 64'b0}, {32'hd7110000, 48'b0});
                transfer(32, 0, {32'hd7100000, 48'b0}); // write cleared FRESH
            end
        $display("PASS mode-0 phase sweep");
        $finish;
    end
endmodule
