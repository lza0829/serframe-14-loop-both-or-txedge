`include "uart_params.vh"
// 回路对读合装顶：把 uart_top 的内部折回改为外部双钩数据通路——
//   uart_top.line_out -> tx_edge_hook（发沿旁路钩/发沿线拍抽头）
//                     -> loop_bypass_hook（回路旁路钩/收字掐空控制）
//                     -> uart_top.ext_line_in（loopback=0）
// 两枚旁路钩在回路验收中真实接入，回路对读页、发沿线拍与通关并卷
// 消费同一条钩后波形事实，不再各执一词。
module loop_readback_top (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        tx_start,
    input  wire [7:0]  tx_data,
    input  wire        use_parity,
    input  wire        odd_mode,
    input  wire        tx_break,     // 发沿旁路钩：1=注入坏帧形状（反向对照 S2）
    input  wire        rx_allow,       // 回路旁路钩：1=折回收字，0=掐空收字列
    output wire        tx_line_raw,    // uart_top 原始发沿
    output wire        tx_line_tap,    // 发沿钩后波形（发沿线拍解帧点）
    output wire        loop_line,      // 回路钩后折回线（接收输入）
    output wire        tx_busy,
    output wire        tx_done,
    output wire [7:0]  rx_data,
    output wire        rx_busy,
    output wire        rx_done,
    output wire        frame_err,
    output wire        parity_err,
    output wire        break_seen,
    output wire        sticky
);
    wire tx_raw;
    wire tx_tap;
    wire fold_line;

    uart_top u_dut (
        .clk(clk), .rst_n(rst_n), .tx_start(tx_start), .tx_data(tx_data),
        .use_parity(use_parity), .odd_mode(odd_mode),
        .loopback(1'b0), .ext_line_in(fold_line),
        .line_out(tx_raw), .tx_busy(tx_busy), .tx_done(tx_done),
        .rx_data(rx_data), .rx_busy(rx_busy), .rx_done(rx_done),
        .frame_err(frame_err), .parity_err(parity_err),
        .break_seen(break_seen), .sticky(sticky)
    );

    tx_edge_hook u_tx_edge_hook (
        .line_in(tx_raw),
        .break_en(tx_break),
        .line_out(tx_tap)
    );

    loop_bypass_hook u_loop_bypass_hook (
        .line_in(tx_tap),
        .rx_allow(rx_allow),
        .line_out(fold_line)
    );

    assign tx_line_raw = tx_raw;
    assign tx_line_tap = tx_tap;
    assign loop_line   = fold_line;
endmodule
