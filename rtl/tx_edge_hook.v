// 发沿旁路钩：串在 uart_top.line_out（发沿线拍源）与回路折叠之间。
// 默认 break_en=0 时全程直通，发沿线拍监视器在钩后抽头上独立成帧解字节；
// break_en=1 时把发沿波形钳在持续低电平，用于“发沿故意弄坏”的反向对照样本，
// 使发沿成帧形状不合格（起/止格位无法成形）。
module tx_edge_hook (
    input  wire line_in,    // 来自 uart_top 的原始发沿 line_out
    input  wire break_en,   // 反向对照故障注入：弄坏发沿成帧形状
    output wire line_out    // 发沿钩后波形：发沿线拍观测点 + 回路钩输入
);
    assign line_out = break_en ? 1'b0 : line_in;
endmodule
