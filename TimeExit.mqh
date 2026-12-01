#ifndef TIME_EXIT_MQH
#define TIME_EXIT_MQH
bool TimeExit(int bars_since_entry, int max_bars)
{
   return max_bars>0 && bars_since_entry>=0 && bars_since_entry>=max_bars;
}
#endif
