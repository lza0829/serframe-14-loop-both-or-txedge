`timescale 1ns/1ps
// 发沿线拍监视器：在发沿旁路钩之后的波形上被动成帧。
// 采样节拍与 uart_rx 同源（接到 DUT baud_gen 的 tick），逐帧解出字节，
// 并对起位槽、偶校验位、止位高电平做形状裁定。
// 每一帧在止位节拍输出一行机器可解析事实：
//   TX_CAPTURE case=<idx> seq=<n> byte=<hex2> shape=<0|1>
// 同时 pulse frame_done / 给出 last_shape_ok 供测试台计数自检。
module tx_wave_monitor (
    input  wire       clk,
    input  wire       rst_n,
    input  wire       tick,
    input  wire       line,
    input  wire [31:0] case_idx,
    output reg        frame_done,
    output reg        last_shape_ok,
    output reg [7:0]  last_byte
);
    localparam [3:0] S_IDLE = 4'd0;
    localparam [3:0] S_START = 4'd1;
    localparam [3:0] S_DATA = 4'd2;
    localparam [3:0] S_PAR = 4'd3;
    localparam [3:0] S_STOP = 4'd4;

    reg [3:0]  state;
    reg [3:0]  bit_idx;
    reg [7:0]  shift;
    reg        shape_bad;
    integer    seq;

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            state          <= S_IDLE;
            bit_idx        <= 4'd0;
            shift          <= 8'h00;
            shape_bad      <= 1'b0;
            seq            <= 0;
            frame_done     <= 1'b0;
            last_shape_ok  <= 1'b0;
            last_byte      <= 8'h00;
        end else begin
            frame_done <= 1'b0;
            case (state)
                S_IDLE: begin
                    if (!line) begin
                        state     <= S_START;
                        bit_idx   <= 4'd0;
                        shape_bad <= 1'b0;
                    end
                end
                S_START: if (tick) begin
                    // 起位槽的采样点必须仍为低
                    if (line !== 1'b0) shape_bad <= 1'b1;
                    state <= S_DATA;
                end
                S_DATA: if (tick) begin
                    shift   <= {line, shift[7:1]}; // 低位先出，与 uart_rx 同序
                    if (bit_idx == 4'd7) begin
                        bit_idx <= 4'd0;
                        state   <= S_PAR;
                    end else begin
                        bit_idx <= bit_idx + 1'b1;
                    end
                end
                S_PAR: if (tick) begin
                    // DUT 固定偶校验：校验位应等于数据奇偶
                    if (line !== (^shift)) shape_bad <= 1'b1;
                    state <= S_STOP;
                end
                S_STOP: if (tick) begin
                    // 止位必须为高；综合形状 = 此前各槽无违规且止位合格
                    last_byte     <= shift;
                    last_shape_ok <= (!shape_bad) && (line === 1'b1);
                    frame_done    <= 1'b1;
                    $display("TX_CAPTURE case=%0d seq=%0d byte=%02h shape=%0d",
                             case_idx, seq, shift,
                             ((!shape_bad) && (line === 1'b1)) ? 1 : 0);
                    seq   <= seq + 1;
                    state <= S_IDLE;
                end
                default: state <= S_IDLE;
            endcase
        end
    end
endmodule
