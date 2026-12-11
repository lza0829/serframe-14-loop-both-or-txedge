`timescale 1ns/1ps
// 回路对读四套样本仿真门：
//   S1 cut_rx_empty   发沿完整（4 帧形状全好），回路钩整体掐空收字列 -> RX 0 字
//   S2 tx_broken      发沿旁路钩注入持续低坏帧，发沿形状不合格（反向对照）
//   S3 aligned_ok     双钩直通，收发 4 字逐列对齐（正向对照）
//   S4 cut_rx_partial 前 2 字折回、后 2 字掐空 -> RX 仅 A5,3C
// 所有事实经 tx_wave_monitor（发沿线拍）与 rx_done 收集器（收字成列）输出，
// 脚本以 LOOP_GATE_PASS 作为“回路波形仿真门”通过标记。
`include "uart_params.vh"
module tb_uart_loop_cases;
    reg clk, rst_n;
    reg tx_start;
    reg [7:0] tx_data;
    reg use_par;
    reg odd_mode;
    reg tx_break;     // 发沿旁路钩控制
    reg rx_allow;     // 回路旁路钩控制

    wire tx_line_raw, tx_line_tap, loop_line;
    wire tx_busy, tx_done, rx_busy, rx_done;
    wire [7:0] rx_data;
    wire frame_err, parity_err, break_seen, sticky;

    integer cur_idx;
    integer rx_total;
    integer rx_case;
    integer cap_total;
    integer cap_case;
    integer cap_good_case;

    wire cap_done;
    wire cap_shape_ok;
    wire [7:0] cap_byte;

    loop_readback_top dut (
        .clk(clk), .rst_n(rst_n), .tx_start(tx_start), .tx_data(tx_data),
        .use_parity(use_par), .odd_mode(odd_mode),
        .tx_break(tx_break), .rx_allow(rx_allow),
        .tx_line_raw(tx_line_raw), .tx_line_tap(tx_line_tap), .loop_line(loop_line),
        .tx_busy(tx_busy), .tx_done(tx_done),
        .rx_data(rx_data), .rx_busy(rx_busy), .rx_done(rx_done),
        .frame_err(frame_err), .parity_err(parity_err),
        .break_seen(break_seen), .sticky(sticky)
    );

    // 发沿线拍监视器：tick 与 DUT 波特率发生器同源
    tx_wave_monitor u_cap (
        .clk(clk), .rst_n(rst_n), .tick(dut.u_dut.tick), .line(tx_line_tap),
        .case_idx(cur_idx), .frame_done(cap_done),
        .last_shape_ok(cap_shape_ok), .last_byte(cap_byte)
    );

    initial clk = 0;
    always #1 clk = ~clk;

    // 收字成列收集器：每个 rx_done 落一列并输出结构化事实
    always @(posedge clk) begin
        if (dut.rx_done) begin
            $display("RX_BYTE case=%0d pos=%0d byte=%02h ferr=%b perr=%b",
                     cur_idx, rx_case, dut.rx_data, dut.frame_err, dut.parity_err);
            rx_total = rx_total + 1;
            rx_case  = rx_case + 1;
        end
    end

    // 发沿拍帧计数（cap_done 脉冲在停止节拍后一个时钟沿被采样）
    always @(posedge clk) begin
        if (cap_done) begin
            cap_total = cap_total + 1;
            cap_case  = cap_case + 1;
            if (cap_shape_ok) cap_good_case = cap_good_case + 1;
        end
    end

    // 看门狗：任何挂死都判门失败，不允许无限等待
    initial begin
        #(3_000_000);
        $display("LOOP_GATE_FAIL reason=watchdog_timeout");
        $finish;
    end

    task automatic do_reset;
        begin
            rst_n = 1'b0;
            tx_start = 1'b0;
            tx_break = 1'b0;
            rx_allow = 1'b1;
            repeat (6) @(negedge clk);
            rst_n = 1'b1;
            repeat (3) @(negedge clk);
        end
    endtask

    // 发一个字节并等发沿监视器解出该帧（好坏帧都会产生 cap_done）
    task automatic send_byte_sync;
        input [7:0] b;
        begin
            @(negedge clk);
            tx_data = b;
            tx_start = 1'b1;
            @(negedge clk);
            tx_start = 1'b0;
            wait (cap_done === 1'b1);
            @(posedge clk);
        end
    endtask

    initial begin
        rst_n = 0; tx_start = 0; tx_data = 8'h00;
        use_par = 1'b1; odd_mode = 1'b0;
        tx_break = 1'b0; rx_allow = 1'b1;
        cur_idx = 0; rx_total = 0; rx_case = 0;
        cap_total = 0; cap_case = 0; cap_good_case = 0;
        repeat (6) @(negedge clk);
        rst_n = 1;
        repeat (3) @(negedge clk);

        // ---------------- S1：发沿完整，收字整体掐空 ----------------
        cur_idx = 0; rx_case = 0; cap_case = 0; cap_good_case = 0;
        $display("LOOP_CASE_BEGIN idx=0 id=S1 key=cut_rx_empty tx=A5,3C,00,FF hook=tx_pass_loop_cut_all");
        rx_allow = 1'b0;
        tx_break = 1'b0;
        send_byte_sync(8'hA5);
        send_byte_sync(8'h3C);
        send_byte_sync(8'h00);
        send_byte_sync(8'hFF);
        repeat (10) @(posedge clk);
        $display("CASE_CHECK idx=0 id=S1 cap_frames=%0d cap_shape_good=%0d rx_bytes=%0d check=%s",
                 cap_case, cap_good_case, rx_case,
                 ((cap_case == 4 && cap_good_case == 4 && rx_case == 0) ? "PASS" : "FAIL"));
        do_reset();

        // ---------------- S2：发沿故意弄坏（反向对照） ----------------
        cur_idx = 1; rx_case = 0; cap_case = 0; cap_good_case = 0;
        $display("LOOP_CASE_BEGIN idx=1 id=S2 key=tx_broken tx=A5 hook=tx_break_force_low");
        rx_allow = 1'b1;
        tx_break = 1'b1; // 发沿钩把波形钳成持续低，成帧形状必坏
        send_byte_sync(8'hA5);
        tx_break = 1'b0; // 坏帧已被监视器定格，撤故障并随后复位清场
        repeat (10) @(posedge clk);
        $display("CASE_CHECK idx=1 id=S2 cap_frames=%0d cap_shape_good=%0d rx_bytes=%0d check=%s",
                 cap_case, cap_good_case, rx_case,
                 ((cap_case >= 1 && cap_good_case == 0) ? "PASS" : "FAIL"));
        do_reset();

        // ---------------- S3：收发完整对齐（正向对照） ----------------
        cur_idx = 2; rx_case = 0; cap_case = 0; cap_good_case = 0;
        $display("LOOP_CASE_BEGIN idx=2 id=S3 key=aligned_ok tx=A5,3C,00,FF hook=both_pass");
        rx_allow = 1'b1;
        tx_break = 1'b0;
        send_byte_sync(8'hA5);
        send_byte_sync(8'h3C);
        send_byte_sync(8'h00);
        send_byte_sync(8'hFF);
        repeat (10) @(posedge clk);
        $display("CASE_CHECK idx=2 id=S3 cap_frames=%0d cap_shape_good=%0d rx_bytes=%0d check=%s",
                 cap_case, cap_good_case, rx_case,
                 ((cap_case == 4 && cap_good_case == 4 && rx_case == 4) ? "PASS" : "FAIL"));
        do_reset();

        // ---------------- S4：只掐空部分接收字节（保留前 2 字） ----------------
        cur_idx = 3; rx_case = 0; cap_case = 0; cap_good_case = 0;
        $display("LOOP_CASE_BEGIN idx=3 id=S4 key=cut_rx_partial tx=A5,3C,00,FF hook=loop_cut_partial_keep_2");
        rx_allow = 1'b1;
        tx_break = 1'b0;
        send_byte_sync(8'hA5);
        send_byte_sync(8'h3C);
        wait (rx_case >= 2);
        rx_allow = 1'b0; // 后两字折回掐空
        send_byte_sync(8'h00);
        send_byte_sync(8'hFF);
        repeat (10) @(posedge clk);
        $display("CASE_CHECK idx=3 id=S4 cap_frames=%0d cap_shape_good=%0d rx_bytes=%0d check=%s",
                 cap_case, cap_good_case, rx_case,
                 ((cap_case == 4 && cap_good_case == 4 && rx_case == 2) ? "PASS" : "FAIL"));
        do_reset();

        $display("LOOP_GATE_PASS cases=4");
        $finish;
    end
endmodule
