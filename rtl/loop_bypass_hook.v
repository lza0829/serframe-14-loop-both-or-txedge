// 回路旁路钩：串在发沿旁路钩输出与 uart_top.ext_line_in（接收折回）之间。
// rx_allow=1 时原样折回，收发逐字对齐；
// rx_allow=0 时把折回线钳在空闲高电平，接收侧看不到任何起位，
// 收字成列被整体掐空（S1）；测试台也可按字节分段拉低，实现只掐空部分接收字节（S4）。
module loop_bypass_hook (
    input  wire line_in,     // 来自发沿旁路钩的波形
    input  wire rx_allow,    // 回路收字放行：1=折回，0=掐空收字列
    output wire line_out    // 送往 uart_top.ext_line_in
);
    assign line_out = rx_allow ? line_in : 1'b1;
endmodule
