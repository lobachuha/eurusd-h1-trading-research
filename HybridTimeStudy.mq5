#property strict
#property version "1.00"
#property description "Research experiment: tester only, not a live trading product."
#include <Trade/Trade.mqh>
#include "HybridSignals.mqh"
#include "ExperimentSignals.mqh"
#include "TimeExit.mqh"

enum StrategyMode { TREND_ONLY=0, RANGE_ONLY=1, COMBINED=2 };
input StrategyMode Mode=COMBINED;
input bool UseRangeADX=true;
input bool UseTwoMA=false;
input bool ExitAtMiddle=false;
input int MaxHoldingBars=0; // 0 disables the time limit
input double RiskPercent=0.5;
input ulong MagicNumber=2601101;
CTrade trade;
int adx_handle=INVALID_HANDLE, ema_handle=INVALID_HANDLE, rsi_handle=INVALID_HANDLE;
int bands_handle=INVALID_HANDLE, atr_handle=INVALID_HANDLE, fast_handle=INVALID_HANDLE;
datetime last_bar=0;
long study_total=0,ready=0,adx_pass=0,band_pass=0,rsi_pass=0,return_pass=0,blocked_position=0,signals=0,rejects=0,orders=0,mean_exits=0,time_exits=0;

int OnInit()
{
   if(!MQLInfoInteger(MQL_TESTER)) { Print("Research version: Strategy Tester only"); return INIT_FAILED; }
   if(RiskPercent<=0 || RiskPercent>5 || MaxHoldingBars<0) return INIT_PARAMETERS_INCORRECT;
   adx_handle=iADX(_Symbol,_Period,14);
   ema_handle=iMA(_Symbol,_Period,200,0,MODE_EMA,PRICE_CLOSE);
   rsi_handle=iRSI(_Symbol,_Period,14,PRICE_CLOSE);
   bands_handle=iBands(_Symbol,_Period,20,0,2.0,PRICE_CLOSE);
   atr_handle=iATR(_Symbol,_Period,14);
   fast_handle=iMA(_Symbol,_Period,50,0,MODE_SMA,PRICE_CLOSE);
   if(adx_handle==INVALID_HANDLE || ema_handle==INVALID_HANDLE || rsi_handle==INVALID_HANDLE || bands_handle==INVALID_HANDLE || atr_handle==INVALID_HANDLE || fast_handle==INVALID_HANDLE) return INIT_FAILED;
   trade.SetExpertMagicNumber(MagicNumber);
   trade.SetTypeFillingBySymbol(_Symbol);
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason)
{
   PrintFormat("STUDY total=%I64d ready=%I64d adx=%I64d band=%I64d rsi=%I64d returned=%I64d blocked_position=%I64d signals=%I64d rejected=%I64d orders=%I64d mean_exits=%I64d time_exits=%I64d",study_total,ready,adx_pass,band_pass,rsi_pass,return_pass,blocked_position,signals,rejects,orders,mean_exits,time_exits);
   if(adx_handle!=INVALID_HANDLE) IndicatorRelease(adx_handle);
   if(ema_handle!=INVALID_HANDLE) IndicatorRelease(ema_handle);
   if(rsi_handle!=INVALID_HANDLE) IndicatorRelease(rsi_handle);
   if(bands_handle!=INVALID_HANDLE) IndicatorRelease(bands_handle);
   if(atr_handle!=INVALID_HANDLE) IndicatorRelease(atr_handle);
   if(fast_handle!=INVALID_HANDLE) IndicatorRelease(fast_handle);
}
bool Value(int handle,int buffer,int shift,double &value)
{
   double a[1];
   if(CopyBuffer(handle,buffer,shift,1,a)!=1 || a[0]==EMPTY_VALUE || !MathIsValidNumber(a[0])) return false;
   value=a[0]; return true;
}
void OnTick()
{
   datetime bar=iTime(_Symbol,_Period,0);
   if(bar==0 || bar==last_bar) return;
   last_bar=bar;
   study_total++;
   if(MaxHoldingBars>0 && PositionSelect(_Symbol) && PositionGetInteger(POSITION_MAGIC)==(long)MagicNumber) {
      datetime entry_time=(datetime)PositionGetInteger(POSITION_TIME);
      int bars_since_entry=iBarShift(_Symbol,_Period,entry_time,false);
      if(bars_since_entry<0) Print("Time exit skipped: entry bar unavailable");
      else if(TimeExit(bars_since_entry,MaxHoldingBars)) {
         ulong ticket=(ulong)PositionGetInteger(POSITION_TICKET);
         bool closed=trade.PositionClose(ticket);
         if(closed && (trade.ResultRetcode()==TRADE_RETCODE_DONE || trade.ResultRetcode()==TRADE_RETCODE_PLACED)) time_exits++;
         else PrintFormat("Time close failed: %u %s",trade.ResultRetcode(),trade.ResultRetcodeDescription());
         return;
      }
   }
   if(Bars(_Symbol,_Period)<220) return;
   double adx,ema,rsi1,rsi2,low1,low2,up1,up2,atr,fast,middle;
   if(!Value(adx_handle,0,1,adx) || !Value(ema_handle,0,1,ema) ||
      !Value(rsi_handle,0,1,rsi1) || !Value(rsi_handle,0,2,rsi2) ||
      !Value(bands_handle,2,1,low1) || !Value(bands_handle,2,2,low2) ||
      !Value(bands_handle,1,1,up1) || !Value(bands_handle,1,2,up2) ||
      !Value(atr_handle,0,1,atr) || !Value(fast_handle,0,1,fast) || !Value(bands_handle,0,1,middle) || atr<=0) return;
   double close1=iClose(_Symbol,_Period,1),close2=iClose(_Symbol,_Period,2);
   if(close1<=0 || close2<=0) return;
   ready++;
   bool adx_ok=RangeGate(adx,UseRangeADX);
   bool below=close2<low2, above=close2>up2;
   bool extreme=(below && rsi2<30) || (above && rsi2>70);
   bool returned=close1>=low1 && close1<=up1;
   if(adx_ok) { adx_pass++; if(below || above) { band_pass++; if(extreme) { rsi_pass++; if(returned) return_pass++; } } }
   if(PositionSelect(_Symbol)) {
      blocked_position++;
      if(ExitAtMiddle && Mode==RANGE_ONLY && PositionGetInteger(POSITION_MAGIC)==(long)MagicNumber) {
         int side=PositionGetInteger(POSITION_TYPE)==POSITION_TYPE_BUY ? 1 : -1;
         if(MeanExit(side,close1,middle)) {
            bool closed=trade.PositionClose(_Symbol);
            if(closed && (trade.ResultRetcode()==TRADE_RETCODE_DONE || trade.ResultRetcode()==TRADE_RETCODE_PLACED)) mean_exits++;
            else PrintFormat("Middle close failed: %u %s",trade.ResultRetcode(),trade.ResultRetcodeDescription());
         }
      }
      return;
   }
   double adx_for_signal=(!UseRangeADX && Mode==RANGE_ONLY) ? 19.0 : adx;
   int direction=Signal(adx_for_signal,close1,ema,rsi2,rsi1,close2,close1,low2,up2,(int)Mode,low1,up1);
   if(UseTwoMA && Mode==TREND_ONLY) {
      int trend=TrendDirection(close1,ema,fast,true);
      direction=0;
      if(adx>25 && trend==1 && rsi2<=50 && rsi1>50) direction=1;
      if(adx>25 && trend==-1 && rsi2>=50 && rsi1<50) direction=-1;
   }
   if(direction==0) return;
   signals++;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick) || tick.ask<=0 || tick.bid<=0) { rejects++; return; }
   double price=direction>0 ? tick.ask : tick.bid;
   double step=SymbolInfoDouble(_Symbol,SYMBOL_TRADE_TICK_SIZE);
   if(step<=0) { rejects++; return; }
   double stop=direction>0 ? MathFloor((price-1.5*atr)/step)*step : MathCeil((price+1.5*atr)/step)*step;
   double distance=MathAbs(price-stop);
   double target=direction>0 ? MathCeil((price+2*distance)/step)*step : MathFloor((price-2*distance)/step)*step;
   stop=NormalizeDouble(stop,_Digits); target=NormalizeDouble(target,_Digits);
   double min_distance=(double)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL)*_Point;
   if(distance<=0 || stop<=0 || target<=0 || (direction>0 && tick.bid-stop<min_distance) || (direction<0 && stop-tick.ask<min_distance)) { rejects++; return; }
   double loss=0;
   ENUM_ORDER_TYPE type=direction>0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   if(!OrderCalcProfit(type,_Symbol,1.0,price,stop,loss) || loss>=0) { rejects++; return; }
   double budget=AccountInfoDouble(ACCOUNT_EQUITY)*RiskPercent/100.0;
   double vstep=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP), vmin=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN), vmax=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX);
   if(vstep<=0 || vmin<=0 || vmax<vmin) { rejects++; return; }
   double volume=MathFloor(MathMin(vmax,budget/(-loss))/vstep+1e-9)*vstep;
   if(volume<vmin) { rejects++; Print("Risk budget below minimum volume; skipping"); return; }
   volume=NormalizeDouble(volume,8);
   double take_profit=(ExitAtMiddle && Mode==RANGE_ONLY) ? 0 : target;
   bool sent=direction>0 ? trade.Buy(volume,_Symbol,0,stop,take_profit,"Hybrid study") : trade.Sell(volume,_Symbol,0,stop,take_profit,"Hybrid study");
   if(!sent || (trade.ResultRetcode()!=TRADE_RETCODE_DONE && trade.ResultRetcode()!=TRADE_RETCODE_PLACED)) { rejects++; PrintFormat("Trade request failed: %u %s",trade.ResultRetcode(),trade.ResultRetcodeDescription()); }
   else orders++;
}
