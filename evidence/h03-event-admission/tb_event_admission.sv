// H03 event-admission and frame-boundary SPI probe (issues #339, #350;
// DR-0008 / DR-0015 / DR-0016).
// Drives 48-bit SPI frames through dx7_core's pins at the contracted minimum
// spacing (4 core clocks/bit * 48 bits + 2-clock CS_N high gap = 194 core
// clocks per transaction) with all 16 voices occupied, and checks per-frame
// conservation across the skid FIFO, 168-entry event queue, and voice
// allocator.  Since #350 it also checks the DEC-014 commit boundary: F_EVPOP
// spends exactly the commit set captured at the frame tick, so an event
// admitted in frame N is popped only in frame N+1 (and a pop never advances
// the read pointer without applying an event).  Mode `tick_edge` lands ONE
// identifiable event (CC 120, all sound off) whose SPI completion falls one
// core clock before, on, or one clock after frame_tick, or during the drain
// of a full commit set, against a second core that receives everything but
// that write, and reports the first compute sample the two cores differ on.
`timescale 1ns/1ps
module tb_event_admission;
    bit clk = 0;
    bit rst_n = 0;
    bit sck = 0;
    bit mosi = 0;
    bit cs_n = 1;
    wire overrun, overflow;
    wire [15:0] live;
    always #5 clk = ~clk;

    dx7_core dut (
        .clk(clk),
        .rst_n(rst_n),
        .spi_sck(sck),
        .spi_mosi(mosi),
        .spi_cs_n(cs_n),
        .spi_miso(),
        .i2s_bclk(),
        .i2s_lrclk(),
        .i2s_d(),
        .tap_frame(),
        .tap_live(live),
        .tap_mix(),
        .tap_mix_valid(),
        .status_overrun(overrun),
        .status_overflow(overflow),
        .state_obs()
    );

    // control stream (tick_edge only): the same stimulus minus the one
    // boundary event, so the first differing compute sample is exactly the
    // first sample the event affects
    bit c_sck = 0, c_mosi = 0, c_cs_n = 1;
    dx7_core dut_ctl (
        .clk(clk),
        .rst_n(rst_n),
        .spi_sck(c_sck),
        .spi_mosi(c_mosi),
        .spi_cs_n(c_cs_n),
        .spi_miso(),
        .i2s_bclk(),
        .i2s_lrclk(),
        .i2s_d(),
        .tap_frame(),
        .tap_live(),
        .tap_mix(),
        .tap_mix_valid(),
        .status_overrun(),
        .status_overflow(),
        .state_obs()
    );

`ifdef H03_MUTATE_DRAIN_UNTIL_EMPTY
    // The pre-snapshot controller stops as soon as the live queue is empty.
    // Use its live occupancy for the empty-queue wait as well as the pop
    // decision; a wrapped snapshot counter would stall a different mutant.
    always @(negedge clk) begin
        if (dut.fc_state == dut.F_EVPOP && dut.evq_empty)
            dut.evq_pop_budget = 9'd0;
        if (dut_ctl.fc_state == dut_ctl.F_EVPOP && dut_ctl.evq_empty)
            dut_ctl.evq_pop_budget = 9'd0;
    end
`endif

    // Called on negedge clk. Each bit occupies 4 core clocks (192 clocks for
    // 48 bits) followed by a 2-clock CS_N high gap = 194 core clocks total.
    // The 48th SCK rise is seen two clocks late by the two-flop sync, so a
    // wire completion is at X + 192 and skid push follows at X + 193.
    task automatic write_spi(input logic page, input logic [7:0] addr,
                             input logic [31:0] data);
        logic [47:0] word_out;
        word_out = {1'b1, 6'b0, page, addr, data};
        cs_n = 0;
        for (int i = 47; i >= 0; i--) begin
            mosi = word_out[i];
            repeat (2) @(negedge clk);
            sck = 1;
            repeat (2) @(negedge clk);
            sck = 0;
        end
        cs_n = 1;
        repeat (2) @(negedge clk);
    endtask

    task automatic write_spi_ctl(input logic page, input logic [7:0] addr,
                                 input logic [31:0] data);
        logic [47:0] word_out;
        word_out = {1'b1, 6'b0, page, addr, data};
        c_cs_n = 0;
        for (int i = 47; i >= 0; i--) begin
            c_mosi = word_out[i];
            repeat (2) @(negedge clk);
            c_sck = 1;
            repeat (2) @(negedge clk);
            c_sck = 0;
        end
        c_cs_n = 1;
        repeat (2) @(negedge clk);
    endtask

    // the same write to both cores in the same clocks
    task automatic write_both(input logic page, input logic [7:0] addr,
                              input logic [31:0] data);
        fork
            write_spi(page, addr, data);
            write_spi_ctl(page, addr, data);
        join
    endtask

    wire [14:0] frame_off = {dut.sample_idx, dut.sample_clk}; // 0..32767

    int f_skid_open     [0:15];
    int f_evq_open      [0:15];
    int f_completions   [0:15]; // synchronized final write edge
    int f_skid_pushes   [0:15]; // wr_wr (skid_push)
    int f_skid_rejects  [0:15]; // skid_push && skid_full
    int f_drains_sec0   [0:15]; // skid_pop && !dr_sec
    int f_drains_sec1   [0:15]; // skid_pop && dr_sec
    int f_evq_admits    [0:15]; // skid_pop && !dr_sec && !evq_full
    int f_evq_rejects   [0:15]; // skid_pop && !dr_sec && evq_full
    int f_sim_pop_rej   [0:15]; // skid_pop && !dr_sec && evq_full && wc_pop_fire
    int f_pops_noteon   [0:15];
    int f_pops_cc123    [0:15]; // subset of non-note-on pops
    int f_pops_other    [0:15];
    int f_occ_attempts  [0:15];
    int f_strikes       [0:15];
    int f_commits       [0:15];
    int f_busy_clks     [0:15]; // cycles with fc_state != F_IDLE
    int f_evpop_last    [0:15]; // last frame_off in F_EVPOP
    int f_first_push    [0:15];
    int f_last_push     [0:15];
    int f_first_drain   [0:15];
    int f_last_drain    [0:15];
    int f_skid_close    [0:15];
    int f_evq_close     [0:15];
    int f_overflow_end  [0:15];
    int f_overrun_end   [0:15];
    int f_budget        [0:15]; // commit set (evq_pop_budget) seen at frame_off 1
    int f_pops_early    [0:15]; // pops of events admitted in the same frame
    int f_rp_lost       [0:15]; // evq_rp advanced without a pop (must stay 0)
    int f_carry_admits   [0:15]; // admissions from prior wire frame (offsets 0 and 1)

    // event lifecycle trace, in arrival order (FIFO): every SEC=0 drain is
    // admitted or rejected exactly once, and the pop sequence must be a
    // prefix of the admission sequence (FIFO order, exactly-once).
    localparam TRACE_MAX = 1024;
    int ev_admit_n = 0, ev_pop_n = 0, ev_rej_n = 0;
    int ev_admit_frame [0:TRACE_MAX-1];
    int ev_admit_off   [0:TRACE_MAX-1];
    int ev_pop_frame   [0:TRACE_MAX-1];
    int ev_pop_off     [0:TRACE_MAX-1];
    int ev_rej_frame   [0:63];
    int ev_rej_off     [0:63];
    logic [36:0] ev_admitted [0:TRACE_MAX-1];
    logic [36:0] ev_popped   [0:TRACE_MAX-1];
    logic [36:0] ev_rejected [0:63];
    bit trace_events = 0;
    // lifecycle of the targeted boundary event (SEC=0, EA_CC, 120)
    int cc_wire_frame = -1, cc_wire_off = -1;
    // The synchronized edge consuming bit 48, before frame_reg_v.
    wire write_complete = !dut.cs_s2 && dut.sck_rise && dut.bit_cnt == 47
                       && dut.frame_captured[47];
    int cc_push_frame = -1, cc_push_off = -1;
    int cc_admit_frame = -1, cc_admit_off = -1;
    int cc_pop_frame = -1, cc_pop_off = -1, cc_pops = 0;
    wire cc_pushing = dut.skid_push && !dut.frame_reg[40]
                   && (dut.frame_reg[39:32] == 8'h02) && (dut.frame_reg[31:0] == 32'd120);
    wire cc_draining = dut.skid_pop && !dut.dr_sec && (dut.dr_a == 8'h02)
                     && (dut.dr_d == 32'd120);
    wire cc_popping = dut.wc_pop_fire && (dut.ev_a == dut.EA_CC)
                    && (dut.ev_d == 32'd120);

    // first-affected-sample witness (tick_edge): at each frame_tick the
    // compute frame just finished is mixbuf[in_sel]; the first sample where
    // the two cores differ is the first sample the boundary event affected
    int diff_frame = -1, diff_sample = -1, diff_ctl_sample0 = 0;
    bit diff_seen = 0;
    always @(posedge clk) begin
        if (dut.rst) begin
            diff_seen = 0;
        end else if (dut.frame_tick && !diff_seen) begin
            for (int s = 63; s >= 0; s--) begin
                if (dut.mixbuf[dut.in_sel][s] !== dut_ctl.mixbuf[dut_ctl.in_sel][s]) begin
                    diff_frame = int'(dut.frame_ctr);
                    diff_sample = s;
                    diff_ctl_sample0 = int'(dut_ctl.mixbuf[dut_ctl.in_sel][0]);
                    diff_seen = 1;
                end
            end
        end
    end

    int cycle = 0;
    int last_push_cycle = -1;
    int last_drain_cycle = -1;
    int rp_last = 0;
    bit check_spacing = 0;

    initial begin
        for (int k = 0; k < 16; k++) begin
            f_first_push[k]  = -1;
            f_last_push[k]   = -1;
            f_first_drain[k] = -1;
            f_last_drain[k]  = -1;
            f_evpop_last[k]  = -1;
            f_budget[k]      = -1;
        end
    end

    always @(posedge clk) begin
        cycle <= cycle + 1;
        if (!dut.rst && dut.frame_ctr < 16'd16) begin
            int fn;
            int off;
            fn = int'(dut.frame_ctr);
            off = int'(frame_off);

            if (off == 0) begin
                f_skid_open[fn] = int'(dut.skid_cnt);
                f_evq_open[fn]  = int'(dut.evq_cnt);
            end
            if (off == 1)
                f_budget[fn] = int'(dut.evq_pop_budget);

            if (write_complete) f_completions[fn]++;
            if (write_complete && dut.frame_captured[40:0] == {1'b0, 8'h02, 32'd120}) begin
                cc_wire_frame = fn;
                cc_wire_off = off;
            end
            if (dut.skid_push) begin
                if (check_spacing && last_push_cycle >= 0 &&
                    (cycle - last_push_cycle) != 194)
                    $fatal(1, "Expected 194-clk spacing on skid_push, got %0d",
                           cycle - last_push_cycle);
                last_push_cycle = cycle;
                f_skid_pushes[fn]++;
                if (cc_pushing) begin
                    cc_push_frame = fn;
                    cc_push_off = off;
                end
                if (f_first_push[fn] < 0) f_first_push[fn] = off;
                f_last_push[fn] = off;
                if (dut.skid_full)
                    f_skid_rejects[fn]++;
            end

            if (dut.skid_pop) begin
                if (check_spacing && last_drain_cycle >= 0 &&
                    (cycle - last_drain_cycle) != 194)
                    $fatal(1, "Expected 194-clk spacing on skid_pop, got %0d",
                           cycle - last_drain_cycle);
                last_drain_cycle = cycle;
                if (f_first_drain[fn] < 0) f_first_drain[fn] = off;
                f_last_drain[fn] = off;
                if (dut.dr_sec) begin
                    f_drains_sec1[fn]++;
                end else begin
                    f_drains_sec0[fn]++;
                    if (dut.evq_full) begin
                        f_evq_rejects[fn]++;
                        if (dut.wc_pop_fire)
                            f_sim_pop_rej[fn]++;
                        if (ev_rej_n >= 64)
                            $fatal(1, "rejection trace overflow");
                        ev_rejected[ev_rej_n] = {dut.dr_a[4:0], dut.dr_d};
                        ev_rej_frame[ev_rej_n] = fn;
                        ev_rej_off[ev_rej_n] = off;
                        if (trace_events)
                            $display("EV reject frame=%0d off=%0d a=%02h d=%08h evq_cnt=%0d pop_same_cycle=%0d",
                                     fn, off, dut.dr_a, dut.dr_d, int'(dut.evq_cnt),
                                     int'(dut.wc_pop_fire));
                        ev_rej_n++;
                    end else begin
                        f_evq_admits[fn]++;
                        if (off <= 1) f_carry_admits[fn]++;
                        if (cc_draining) begin
                            cc_admit_frame = fn;
                            cc_admit_off = off;
                        end
                        if (ev_admit_n >= TRACE_MAX)
                            $fatal(1, "admission trace overflow");
                        ev_admitted[ev_admit_n] = {dut.dr_a[4:0], dut.dr_d};
                        ev_admit_frame[ev_admit_n] = fn;
                        ev_admit_off[ev_admit_n] = off;
                        if (trace_events && (dut.dr_a[4:0] == dut.EA_CC))
                            $display("EV admit frame=%0d off=%0d a=%02h d=%08h evq_cnt=%0d budget_left=%0d",
                                     fn, off, dut.dr_a, dut.dr_d, int'(dut.evq_cnt),
                                     int'(dut.evq_pop_budget));
                        ev_admit_n++;
                    end
                end
            end

            if (dut.fc_commit && dut.shd_commit)
                f_commits[fn]++;

            if (dut.fc_state == dut.F_EVPOP)
                f_evpop_last[fn] = off;

            if (dut.wc_pop_fire) begin
                // an admission at offset 0 is the F_COMMIT-cycle drain of a
                // write received in the closing frame: it is in the set
                if (ev_admit_frame[ev_pop_n] == fn && ev_admit_off[ev_pop_n] > 1)
                    f_pops_early[fn]++;
                if (ev_pop_n >= TRACE_MAX)
                    $fatal(1, "pop trace overflow");
                ev_popped[ev_pop_n] = dut.evq_out;
                ev_pop_frame[ev_pop_n] = fn;
                ev_pop_off[ev_pop_n] = off;
                if (trace_events && (dut.ev_a == dut.EA_CC))
                    $display("EV pop frame=%0d off=%0d a=%02h d=%08h pops_before_in_frame=%0d",
                             fn, off, dut.ev_a, dut.ev_d,
                             f_pops_noteon[fn] + f_pops_other[fn]);
                ev_pop_n++;
                if (cc_popping) begin
                    cc_pop_frame = fn;
                    cc_pop_off = off;
                    cc_pops++;
                end
                if (dut.ev_a == dut.EA_NOTEON)
                    f_pops_noteon[fn]++;
                else begin
                    f_pops_other[fn]++;
                    if (dut.ev_a == dut.EA_CC && dut.ev_d[7:0] == 8'd123)
                        f_pops_cc123[fn]++;
                end
            end
            // the read pointer moves only on an applying pop
            if (int'(dut.evq_rp) != rp_last && !dut.wc_pop_fire)
                f_rp_lost[fn]++;
            rp_last = (dut.wc_pop_fire) ? int'(dut.wc_rp_next)
                                        : int'(dut.evq_rp);

            if (dut.fc_state == dut.F_ALLOC && !dut.free_found)
                f_occ_attempts[fn]++;

            if (dut.fc_state == dut.F_NN_BOOK)
                f_strikes[fn]++;

            if (dut.fc_state != dut.F_IDLE)
                f_busy_clks[fn]++;

            if (off == 32767) begin
                int next_skid;
                int next_evq;
                next_skid = int'(dut.skid_cnt)
                          + ((dut.skid_push && !dut.skid_full) ? 1 : 0)
                          - (dut.skid_pop ? 1 : 0);
                next_evq  = int'(dut.evq_cnt)
                          + ((dut.skid_pop && !dut.dr_sec && !dut.evq_full) ? 1 : 0)
                          - (dut.wc_pop_fire ? 1 : 0);
                f_skid_close[fn] = next_skid;
                f_evq_close[fn]  = next_evq;
                f_overflow_end[fn] = int'(overflow
                    || (dut.skid_push && dut.skid_full)
                    || (dut.skid_pop && !dut.dr_sec && dut.evq_full));
                f_overrun_end[fn]  = int'(overrun || (dut.fc_state != dut.F_IDLE));
            end
        end
    end
    task automatic print_and_check_frame(input int fn);
        int drains_tot;
        int pops_tot;
        drains_tot = f_drains_sec0[fn] + f_drains_sec1[fn];
        pops_tot   = f_pops_noteon[fn] + f_pops_other[fn];
        if (f_skid_open[fn] + (f_skid_pushes[fn] - f_skid_rejects[fn]) - drains_tot
            != f_skid_close[fn])
            $fatal(1, "Skid conservation failed in frame %0d", fn);
        if (f_drains_sec0[fn] != f_evq_admits[fn] + f_evq_rejects[fn])
            $fatal(1, "SEC=0 drain split failed in frame %0d", fn);
        if (f_evq_open[fn] + f_evq_admits[fn] - pops_tot != f_evq_close[fn])
            $fatal(1, "EVQ conservation failed in frame %0d", fn);
        // DEC-014 commit boundary (issue #350): the commit set is the
        // opening occupancy plus the F_COMMIT-cycle admission, and nothing
        // admitted later in the frame is popped in it; the read pointer
        // never moves without a pop.
        if (f_budget[fn] >= 0 && f_budget[fn] != f_evq_open[fn] + f_carry_admits[fn])
            $fatal(1, "DEC-014 commit set mismatch in frame %0d: budget=%0d but opening occupancy %0d plus closing-frame admissions %0d",
                   fn, f_budget[fn], f_evq_open[fn], f_carry_admits[fn]);
        if (f_pops_early[fn] != 0)
            $fatal(1, "DEC-014 commit boundary violated: %0d pop(s) in frame %0d applied events admitted in frame %0d (drain-until-empty schedule; commit set %0d, pops %0d)",
                   f_pops_early[fn], fn, fn, f_budget[fn], pops_tot);
        if (f_budget[fn] >= 0 && pops_tot != f_budget[fn])
            $fatal(1, "DEC-014 commit set not spent exactly in frame %0d: %0d pops of budget %0d",
                   fn, pops_tot, f_budget[fn]);
        if (f_rp_lost[fn] != 0)
            $fatal(1, "evq_rp advanced %0d time(s) without applying a pop in frame %0d",
                   f_rp_lost[fn], fn);
        $display("FRAME %0d skid_open=%0d completions=%0d skid_pushes=%0d skid_rej=%0d drains_sec0=%0d drains_sec1=%0d skid_close=%0d evq_open=%0d evq_admit=%0d evq_rej=%0d sim_pop_rej=%0d pops_noteon=%0d pops_other=%0d pops_cc123=%0d evq_close=%0d occ_attempts=%0d strikes=%0d commits=%0d busy_clks=%0d first_push=%0d last_push=%0d first_drain=%0d last_drain=%0d evpop_last=%0d overflow=%0d overrun=%0d budget=%0d carry_admits=%0d pops_early=%0d rp_lost=%0d",
                 fn, f_skid_open[fn], f_completions[fn], f_skid_pushes[fn], f_skid_rejects[fn],
                 f_drains_sec0[fn], f_drains_sec1[fn], f_skid_close[fn],
                 f_evq_open[fn], f_evq_admits[fn], f_evq_rejects[fn],
                 f_sim_pop_rej[fn], f_pops_noteon[fn], f_pops_other[fn], f_pops_cc123[fn],
                 f_evq_close[fn], f_occ_attempts[fn], f_strikes[fn],
                 f_commits[fn], f_busy_clks[fn], f_first_push[fn],
                 f_last_push[fn], f_first_drain[fn], f_last_drain[fn],
                 f_evpop_last[fn], f_overflow_end[fn], f_overrun_end[fn],
                 f_budget[fn], f_carry_admits[fn], f_pops_early[fn], f_rp_lost[fn]);
    endtask

    task automatic wait_frame_off(input int target_frame, input int target_off);
        while (!(int'(dut.frame_ctr) == target_frame && int'(frame_off) == target_off))
            @(negedge clk);
    endtask

    // FIFO order / exactly-once: the popped sequence is a prefix of the
    // admitted sequence; every rejected write has a later admitted retry
    // (same word) unless `retry_required` is 0
    task automatic check_event_trace(input bit retry_required);
        for (int k = 0; k < ev_pop_n; k++)
            if (ev_popped[k] !== ev_admitted[k])
                $fatal(1, "EVQ FIFO order / exactly-once violated: pop %0d is a=%02h d=%08h (frame %0d off %0d) but admission %0d is a=%02h d=%08h",
                       k, ev_popped[k][36:32], ev_popped[k][31:0], ev_pop_frame[k], ev_pop_off[k],
                       k, ev_admitted[k][36:32], ev_admitted[k][31:0]);
        for (int r = 0; r < ev_rej_n && retry_required; r++) begin
            // the rejected instance never entered the queue; its retry is
            // the admission of the same word after the rejection time, and
            // it must have been applied exactly once by the end of the run
            int retries;
            int retry_k;
            int pops_of_retry;
            retries = 0;
            retry_k = -1;
            for (int k = 0; k < ev_admit_n; k++)
                if (ev_admitted[k] === ev_rejected[r]
                    && ev_admit_frame[k] * 32768 + ev_admit_off[k]
                       > ev_rej_frame[r] * 32768 + ev_rej_off[r]) begin
                    retries++;
                    retry_k = k;
                end
            if (retries != 1)
                $fatal(1, "rejected write a=%02h d=%08h at frame %0d off %0d has %0d retries (exactly-once needs one)",
                       ev_rejected[r][36:32], ev_rejected[r][31:0], ev_rej_frame[r], ev_rej_off[r], retries);
            pops_of_retry = (retry_k < ev_pop_n) ? 1 : 0;
            if (pops_of_retry != 1)
                $fatal(1, "retried write a=%02h d=%08h was admitted at frame %0d off %0d but never applied",
                       ev_rejected[r][36:32], ev_rejected[r][31:0], ev_admit_frame[retry_k], ev_admit_off[retry_k]);
            $display("RETRY reject_frame=%0d reject_off=%0d a=%02h d=%08h retry_admit_frame=%0d retry_admit_off=%0d retry_pop_frame=%0d retry_pop_off=%0d pops=%0d",
                     ev_rej_frame[r], ev_rej_off[r], ev_rejected[r][36:32], ev_rejected[r][31:0],
                     ev_admit_frame[retry_k], ev_admit_off[retry_k],
                     ev_pop_frame[retry_k], ev_pop_off[retry_k], pops_of_retry);
        end
    endtask

    string mode;
    string edge_sel;
    int burst;
    bit reset_patch;
    int exp_wire_frame, exp_wire_off, exp_pop_frame;

    initial begin
        if (!$value$plusargs("mode=%s", mode))
            mode = "burst";
        if (!$value$plusargs("edge=%s", edge_sel))
            edge_sel = "before";
        reset_patch = $test$plusargs("reset_patch");

        repeat (10) @(negedge clk);
        rst_n = 1;
        repeat (10) @(negedge clk);

        if (mode == "tick_edge") begin
            // both cores: the same sustained patch and the same 16 occupying
            // note-ons; only dut receives the boundary event
            write_both(1, 8'h20, 32'h63636363);  // op 6 (carrier in alg 1) rates
            write_both(1, 8'h28, 32'h00636363);  // sustain at level 99
            write_both(1, 8'h38, 32'd99);        // output level 99
            write_both(1, 8'h42, 0);             // commit patch
            for (int note = 40; note < 56; note++)
                write_both(0, 0, 32'h6400 + note);   // occupy all 16 voices
            trace_events = 1;
            if (edge_sel == "drain") begin
                // 168 note-ons fill the queue in frame 3 (opening commit
                // set 168); the boundary event completes at frame 4 offset
                // 493, while F_EVPOP is spending that set
                wait_frame_off(2, 32752);
                check_spacing = 1;
                last_push_cycle = -1;
                last_drain_cycle = -1;
                for (int i = 0; i < 168; i++)
                    write_both(0, 0, 32'h6400 + ((60 + i) % 128));
                check_spacing = 0;
                wait_frame_off(4, 300);
                // F_EVPOP is spending the 168-entry commit set of frame 4
                if (live !== 16'hffff || dut.evq_pop_budget == 0 || dut.evq_pop_budget >= 168
                    || dut.fc_state == dut.F_IDLE || overrun || overflow)
                    $fatal(1, "Invalid setup before drain-edge event (budget_left=%0d evq_cnt=%0d)",
                           int'(dut.evq_pop_budget), int'(dut.evq_cnt));
                write_spi(0, 2, 32'd120);        // CC 120 all sound off, dut only
            end else begin
                int start_off;
                case (edge_sel)
                    "before": start_off = 32766 - 192;  // completion 1 clk before the tick
                    "on":     start_off = 32767 - 192;  // completion on the tick cycle
                    "after":  start_off = 32768 - 192;  // completion 1 clk after the tick
                    default: $fatal(1, "Use +edge=before, on, after or drain");
                endcase
                wait_frame_off(3, start_off);
                if (live !== 16'hffff || dut.evq_cnt !== 0 || overrun || overflow)
                    $fatal(1, "Invalid setup before tick_edge");
                write_spi(0, 2, 32'd120);        // CC 120 all sound off, dut only
            end
            wait_frame_off(7, 16);
            print_and_check_frame(3);
            print_and_check_frame(4);
            print_and_check_frame(5);
            print_and_check_frame(6);
            if (!diff_seen)
                $fatal(1, "boundary event never changed the compute stream");
            $display("EDGE case=%0s wire_frame=%0d wire_off=%0d push_frame=%0d push_off=%0d admit_frame=%0d admit_off=%0d pop_frame=%0d pop_off=%0d pops=%0d diff_frame=%0d diff_sample=%0d ctl_sample0=%0d",
                     edge_sel, cc_wire_frame, cc_wire_off, cc_push_frame, cc_push_off, cc_admit_frame, cc_admit_off,
                     cc_pop_frame, cc_pop_off, cc_pops, diff_frame, diff_sample, diff_ctl_sample0);
            // expected placement of the completion relative to the frame-3 tick
            // (tick_edge drain: the frame-4 drain of a 168-entry commit set)
            if (edge_sel == "drain") begin
                exp_wire_frame = 4; exp_wire_off = 492; exp_pop_frame = 5;
            end else if (edge_sel == "before") begin
                exp_wire_frame = 3; exp_wire_off = 32766; exp_pop_frame = 4;
            end else if (edge_sel == "on") begin
                exp_wire_frame = 3; exp_wire_off = 32767; exp_pop_frame = 4;
            end else begin
                exp_wire_frame = 4; exp_wire_off = 0; exp_pop_frame = 5;
            end
            if (cc_wire_frame != exp_wire_frame || cc_wire_off != exp_wire_off)
                $fatal(1, "tick_edge placement: completion at frame %0d off %0d, expected %0d/%0d",
                       cc_wire_frame, cc_wire_off, exp_wire_frame, exp_wire_off);
            if (cc_push_frame * 32768 + cc_push_off != cc_wire_frame * 32768 + cc_wire_off + 1)
                $fatal(1, "skid push did not follow wire completion by one clock");
            check_event_trace(0);
            if (cc_admit_frame < 0)
                $fatal(1, "tick_edge: the boundary event was rejected instead of admitted");
            if (cc_admit_frame * 32768 + cc_admit_off != cc_push_frame * 32768 + cc_push_off + 1)
                $fatal(1, "tick_edge: admission not the clock after skid push (admit %0d/%0d, completion %0d/%0d)",
                       cc_admit_frame, cc_admit_off, cc_push_frame, cc_push_off);
            // DEC-014: applied in the frame after the one it was received in,
            // during that frame's control phase (first F_EVPOP cycle, before
            // any sample of the frame is computed), exactly once
            if (cc_pop_frame != exp_pop_frame || cc_pop_frame != cc_wire_frame + 1 || cc_pop_off != ((edge_sel == "on") ? 2 : 1) || cc_pops != 1)
                $fatal(1, "DEC-014 commit boundary violated for the boundary event: completion %0d/%0d admitted %0d/%0d popped %0d/%0d (%0d pops), expected one pop in frame %0d",
                       cc_push_frame, cc_push_off, cc_admit_frame, cc_admit_off,
                       cc_pop_frame, cc_pop_off, cc_pops, exp_pop_frame);
            if (diff_ctl_sample0 == 0)
                $fatal(1, "first-affected-sample witness inconclusive: control sample 0 of frame %0d is 0", diff_frame);
            if (diff_frame != cc_pop_frame || diff_sample != 0)
                $fatal(1, "DEC-014 first affected sample: streams first differ at frame %0d sample %0d, expected frame %0d sample 0",
                       diff_frame, diff_sample, cc_pop_frame);
            $finish;
        end

        if (!reset_patch) begin
            write_spi(1, 8'h20, 32'h63636363);  // op 6 (carrier in alg 1) rates
            write_spi(1, 8'h28, 32'h00636363);  // sustain at level 99
            write_spi(1, 8'h38, 32'd99);        // output level 99
        end
        write_spi(1, 8'h42, 0);                 // commit patch
        for (int note = 40; note < 56; note++)
            write_spi(0, 0, 32'h6400 + note);   // occupy all 16 voices

        if (mode == "burst") begin
            if (!$value$plusargs("burst=%d", burst) ||
                !(burst inside {100, 168, 169}))
                $fatal(1, "Use +burst=100, 168 or 169");
            wait_frame_off(2, 32671); // sample_idx=63, sample_clk=415
            if (live !== 16'hffff || dut.evq_cnt !== 0 || overrun || overflow)
                $fatal(1, "Invalid setup before burst");
            check_spacing = 1;
            last_push_cycle = -1;
            last_drain_cycle = -1;
            for (int i = 0; i < burst; i++)
                write_spi(0, 0, 32'h6400 + ((60 + i) % 128));
            check_spacing = 0;
            wait_frame_off(5, 16);
            print_and_check_frame(3);
            print_and_check_frame(4);
            check_event_trace(0);
            if (f_skid_pushes[3] != burst ||
                f_drains_sec0[3] != burst ||
                f_skid_rejects[3] != 0 ||
                f_evq_rejects[3] != int'(burst == 169) ||
                f_pops_noteon[4] != burst - int'(burst == 169) ||
                f_occ_attempts[4] != f_pops_noteon[4] ||
                f_strikes[4] != (reset_patch ? 0 : f_pops_noteon[4]) ||
                f_budget[4] != f_evq_open[4] + f_evq_admits[4] ||
                f_overflow_end[4] != int'(burst == 169) ||
                f_overrun_end[4] != 0)
                $fatal(1, "Burst probe assertion failed");
        end else if (mode == "phase_max") begin
            wait_frame_off(2, 32575);
            if (live !== 16'hffff || dut.evq_cnt !== 0 || overrun || overflow)
                $fatal(1, "Invalid setup before phase_max");
            check_spacing = 1;
            last_push_cycle = -1;
            last_drain_cycle = -1;
            for (int i = 0; i < 170; i++)
                write_spi(0, 0, 32'h6400 + ((60 + i) % 128));
            check_spacing = 0;
            wait_frame_off(6, 16);
            print_and_check_frame(2);
            print_and_check_frame(3);
            print_and_check_frame(4);
            print_and_check_frame(5);
            check_event_trace(0);
            if (f_skid_pushes[3] != 169 ||
                f_first_push[3] != 0 || f_last_push[3] != 32592 ||
                f_pops_noteon[3] != 1 || f_evq_admits[3] != 169 || f_evq_rejects[3] != 0 ||
                f_skid_rejects[3] != 0 || f_evq_close[3] != 168 ||
                f_skid_pushes[4] != 1 || f_first_push[4] != 18 ||
                f_evq_admits[4] != 1 ||
                // the frame-4 arrival is NOT applied in frame 4
                f_pops_noteon[4] != 168 || f_strikes[4] != 168 ||
                f_budget[4] != 168 || f_evq_close[4] != 1 ||
                f_evq_open[5] != 1 || f_pops_noteon[5] != 1 ||
                f_strikes[5] != 1 || f_evq_close[5] != 0 ||
                f_overflow_end[4] != 0 ||
                f_overrun_end[4] != 0 || f_overrun_end[5] != 0)
                $fatal(1, "phase_max probe assertion failed");
        end else if (mode == "skid_straddle") begin
            wait_frame_off(2, 32574);
            if (live !== 16'hffff || dut.evq_cnt !== 0 || overrun || overflow)
                $fatal(1, "Invalid setup before skid_straddle");
            check_spacing = 1;
            last_push_cycle = -1;
            last_drain_cycle = -1;
            for (int i = 0; i < 169; i++)
                write_spi(0, 0, 32'h6400 + ((60 + i) % 128));
            check_spacing = 0;
            wait_frame_off(5, 16);
            print_and_check_frame(2);
            print_and_check_frame(3);
            print_and_check_frame(4);
            check_event_trace(0);
            if (f_skid_pushes[2] != 1 || f_first_push[2] != 32767 ||
                f_skid_close[2] != 1 || f_skid_open[3] != 1 ||
                f_skid_pushes[3] != 168 || f_drains_sec0[3] != 169 ||
                f_first_drain[3] != 0 || f_last_drain[3] != 32592 ||
                f_evq_admits[3] != 169 || f_evq_rejects[3] != 0 ||
                // the completion at frame 2 offset 32767 is still in the
                // skid FIFO at the tick and belongs to frame 3's commit set
                f_budget[3] != 1 ||
                f_pops_noteon[3] != 1 || f_strikes[3] != 1 ||
                f_evq_close[3] != 168 || f_budget[4] != 168 ||
                f_pops_noteon[4] != 168 ||
                f_strikes[4] != 168 || f_overflow_end[4] != 0 ||
                f_overrun_end[4] != 0)
                $fatal(1, "skid_straddle probe assertion failed");
        end else if (mode == "sim_pop_reject") begin
            wait_frame_off(2, 32751);
            if (live !== 16'hffff || dut.evq_cnt !== 0 || overrun || overflow)
                $fatal(1, "Invalid setup before sim_pop_reject");
            check_spacing = 1;
            last_push_cycle = -1;
            last_drain_cycle = -1;
            for (int i = 0; i < 170; i++)
                write_spi(0, 0, 32'h6400 + ((60 + i) % 128));
            // the host retries the write rejected at frame 4 offset 1
            // (write #169, note 100) later in the same frame
            check_spacing = 0;
            wait_frame_off(4, 1000);
            write_spi(0, 0, 32'h6400 + 100);
            wait_frame_off(6, 16);
            print_and_check_frame(3);
            print_and_check_frame(4);
            print_and_check_frame(5);
            check_event_trace(1);
            if (f_skid_pushes[3] != 168 ||
                f_first_push[3] != 176 || f_last_push[3] != 32574 ||
                f_evq_close[3] != 168 || f_overflow_end[3] != 0 ||
                f_evq_open[4] != 168 || f_skid_pushes[4] != 3 ||
                f_first_push[4] != 0 || f_last_push[4] != 1193 ||
                f_first_drain[4] != 1 || f_last_drain[4] != 1194 ||
                f_evq_rejects[4] != 1 || f_sim_pop_rej[4] != 1 ||
                f_evq_admits[4] != 2 || f_budget[4] != 168 ||
                f_pops_noteon[4] != 168 || f_strikes[4] != 168 ||
                f_evq_close[4] != 2 ||
                f_overflow_end[4] != 1 ||
                f_overrun_end[4] != 0 ||
                // both frame-4 admissions, including the retry, apply in frame 5
                f_evq_open[5] != 2 || f_budget[5] != 2 ||
                f_pops_noteon[5] != 2 || f_strikes[5] != 2 ||
                f_evq_close[5] != 0 || f_overrun_end[5] != 0)
                $fatal(1, "sim_pop_reject probe assertion failed");
        end else if (mode == "carry_replenish" || mode == "carry_cc123") begin
            bit mixed;
            mixed = mode == "carry_cc123";
            wait_frame_off(2, 32752);
            if (live !== 16'hffff || dut.evq_cnt !== 0 || overrun || overflow)
                $fatal(1, "Invalid setup before carry_replenish");
            check_spacing = 1;
            last_push_cycle = -1;
            last_drain_cycle = -1;
            for (int i = 0; i < 337; i++) begin
                if (mixed && i == 0)
                    write_spi(0, 2, 32'd123);
                else
                    write_spi(0, 0, 32'h6400 + ((60 + i) % 128));
            end
            check_spacing = 0;
            wait_frame_off(6, 16);
            print_and_check_frame(3);
            print_and_check_frame(4);
            print_and_check_frame(5);
            check_event_trace(0);
            if (f_skid_pushes[3] != 168 || f_evq_admits[3] != 168 ||
                f_evq_close[3] != 168 || f_overflow_end[3] != 0 ||
                f_evq_open[4] != 168 || f_budget[4] != 168 ||
                f_skid_pushes[4] != 169 ||
                f_first_push[4] != 1 || f_last_push[4] != 32593 ||
                f_first_drain[4] != 2 || f_last_drain[4] != 32594 ||
                // no accepted frame-4 arrival is applied in frame 4; the
                // 169th arrival meets a full queue and is rejected (DR-0015)
                f_pops_noteon[4] != 168 - int'(mixed) ||
                f_pops_cc123[4] != int'(mixed) || f_pops_other[4] != int'(mixed) ||
                f_strikes[4] != 168 - int'(mixed) ||
                f_evq_admits[4] != 168 || f_evq_rejects[4] != 1 ||
                f_sim_pop_rej[4] != 0 ||
                f_commits[4] != 0 || f_evq_close[4] != 168 ||
                (!mixed && f_evpop_last[4] != 4369) ||
                f_overflow_end[4] != 1 || f_overrun_end[4] != 0 ||
                f_evq_open[5] != 168 || f_budget[5] != 168 ||
                f_pops_noteon[5] != 168 ||
                f_strikes[5] != 168 || f_evq_close[5] != 0 ||
                f_overflow_end[5] != 1 || f_overrun_end[5] != 0)
                $fatal(1, "carry_replenish probe assertion failed");
        end else begin
            $fatal(1, "Unknown +mode=%s", mode);
        end
        $finish;
    end

    initial #5000000 $fatal(1, "Frame watchdog");
endmodule
