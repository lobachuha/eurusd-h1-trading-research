#property strict
#property version "1.00"
#property description "Research experiment: tester only, not a live trading product."
#include <Trade/Trade.mqh>
#include "HybridSignals.mqh"

enum StrategyMode { TREND_ONLY=0, RANGE_ONLY=1, COMBINED=2 };
input StrategyMode Mode=COMBINED;
input double RiskPercent=0.5;
input ulong MagicNumber=2601101;
CTrade trade;
int adx_handle=INVALID_HANDLE, ema_handle=INVALID_HANDLE, rsi_handle=INVALID_HANDLE;
int bands_handle=INVALID_HANDLE, atr_handle=INVALID_HANDLE;
datetime last_bar=0;

int OnInit()
{
   if(!MQLInfoInteger(MQL_TESTER)) { Print("Research version: Strategy Tester only"); return INIT_FAILED; }
   if(RiskPercent<=0 || RiskPercent>5) return INIT_PARAMETERS_INCORRECT;
   adx_handle=iADX(_Symbol,_Period,14);
   ema_handle=iMA(_Symbol,_Period,200,0,MODE_EMA,PRICE_CLOSE);
   rsi_handle=iRSI(_Symbol,_Period,14,PRICE_CLOSE);
   bands_handle=iBands(_Symbol,_Period,20,0,2.0,PRICE_CLOSE);
   atr_handle=iATR(_Symbol,_Period,14);
   if(adx_handle==INVALID_HANDLE || ema_handle==INVALID_HANDLE || rsi_handle==INVALID_HANDLE || bands_handle==INVALID_HANDLE || atr_handle==INVALID_HANDLE) return INIT_FAILED;
   trade.SetExpertMagicNumber(MagicNumber);
   trade.SetTypeFillingBySymbol(_Symbol);
   return INIT_SUCCEEDED;
}
void OnDeinit(const int reason)
{
   if(adx_handle!=INVALID_HANDLE) IndicatorRelease(adx_handle);
   if(ema_handle!=INVALID_HANDLE) IndicatorRelease(ema_handle);
   if(rsi_handle!=INVALID_HANDLE) IndicatorRelease(rsi_handle);
   if(bands_handle!=INVALID_HANDLE) IndicatorRelease(bands_handle);
   if(atr_handle!=INVALID_HANDLE) IndicatorRelease(atr_handle);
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
   if(PositionSelect(_Symbol) || Bars(_Symbol,_Period)<220) return;
   double adx,ema,rsi1,rsi2,low1,low2,up1,up2,atr;
   if(!Value(adx_handle,0,1,adx) || !Value(ema_handle,0,1,ema) ||
      !Value(rsi_handle,0,1,rsi1) || !Value(rsi_handle,0,2,rsi2) ||
      !Value(bands_handle,2,1,low1) || !Value(bands_handle,2,2,low2) ||
      !Value(bands_handle,1,1,up1) || !Value(bands_handle,1,2,up2) ||
      !Value(atr_handle,0,1,atr) || atr<=0) return;
   double close1=iClose(_Symbol,_Period,1),close2=iClose(_Symbol,_Period,2);
   if(close1<=0 || close2<=0) return;
   int direction=Signal(adx,close1,ema,rsi2,rsi1,close2,close1,low2,up2,(int)Mode,low1,up1);
   if(direction==0) return;
   MqlTick tick;
   if(!SymbolInfoTick(_Symbol,tick) || tick.ask<=0 || tick.bid<=0) return;
   double price=direction>0 ? tick.ask : tick.bid;
   double step=SymbolInfoDouble(_Symbol,SYMBOL_TRADE_TICK_SIZE);
   if(step<=0) return;
   double stop=direction>0 ? MathFloor((price-1.5*atr)/step)*step : MathCeil((price+1.5*atr)/step)*step;
   double distance=MathAbs(price-stop);
   double target=direction>0 ? MathCeil((price+2*distance)/step)*step : MathFloor((price-2*distance)/step)*step;
   stop=NormalizeDouble(stop,_Digits); target=NormalizeDouble(target,_Digits);
   double min_distance=(double)SymbolInfoInteger(_Symbol,SYMBOL_TRADE_STOPS_LEVEL)*_Point;
   if(distance<=0 || stop<=0 || target<=0 || (direction>0 && tick.bid-stop<min_distance) || (direction<0 && stop-tick.ask<min_distance)) return;
   double loss=0;
   ENUM_ORDER_TYPE type=direction>0 ? ORDER_TYPE_BUY : ORDER_TYPE_SELL;
   if(!OrderCalcProfit(type,_Symbol,1.0,price,stop,loss) || loss>=0) return;
   double budget=AccountInfoDouble(ACCOUNT_EQUITY)*RiskPercent/100.0;
   double vstep=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_STEP), vmin=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MIN), vmax=SymbolInfoDouble(_Symbol,SYMBOL_VOLUME_MAX);
   if(vstep<=0 || vmin<=0 || vmax<vmin) return;
   double volume=MathFloor(MathMin(vmax,budget/(-loss))/vstep+1e-9)*vstep;
   if(volume<vmin) { Print("Risk budget below minimum volume; skipping"); return; }
   volume=NormalizeDouble(volume,8);
   bool sent=direction>0 ? trade.Buy(volume,_Symbol,0,stop,target,"Hybrid research") : trade.Sell(volume,_Symbol,0,stop,target,"Hybrid research");
   if(!sent || (trade.ResultRetcode()!=TRADE_RETCODE_DONE && trade.ResultRetcode()!=TRADE_RETCODE_PLACED)) PrintFormat("Trade request failed: %u %s",trade.ResultRetcode(),trade.ResultRetcodeDescription());
}
