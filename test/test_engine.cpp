#define WIN32_LEAN_AND_MEAN
#define NOGDI
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <string>
#include <vector>
#include <unordered_map>
static void Log(const char* fmt, ...) { va_list ap; va_start(ap, fmt); vprintf(fmt, ap); va_end(ap); printf("\n"); }
struct Config { bool showFlagged=false; float maxDist=65; } g_cfg;
#define RD32(a) (*(volatile unsigned*)(a))
struct ObjInfo { char tag[24]; float pos[3]; float head; unsigned char type; bool isPC; unsigned id; int hp; };
static ObjInfo g_objs[600]; static int g_objCount=0; static char g_modName[20]={0}; static int g_scanState=0;
static bool g_objUsable=true, g_uiMenu=false, g_uiConv=false, g_anyAliveHp=true;
static char g_questsPath[MAX_PATH]={0};
#include "../proxy/quest_engine.inc"
static void AddObj(const char* tag, unsigned char type){ ObjInfo& o=g_objs[g_objCount++]; memset(&o,0,sizeof o); strcpy(o.tag,tag); o.type=type; o.hp=100; }
static void SetGV(int slot,const char* name,int type,int idx){ strcpy(g_gvName[slot],name); g_gvInfo[slot]=(unsigned short)((type<<14)|idx); }
int main(int argc,char**argv){
  strcpy(g_questsPath, argv[1]);
  { char* pp = new char[MAX_PATH]; strcpy(pp, argv[1]); InterlockedExchange(&g_dbLoading, 1); LoadQuestsThread(pp); }
  printf("db=%p modules=%d markers=%d\n",(void*)g_db,g_dbModules,g_dbMarkers);
  if(!g_db) return 1;
  // simulate 203tel: Harra available (journal high_stakes=0, global 203TEL_Harra==0)
  strcpy(g_modName,"203tel"); g_scanState=1; g_stateOk=1; g_gvHave=true; g_gvEpoch=1;
  SetGV(10,"203TEL_Harra",1,5); g_gvNum[5]=0;
  AddObj("harra",5); AddObj("203_TSF2",5); AddObj("someone",5); AddObj("deadguy",5); g_objs[g_objCount-1].hp=0;
  g_jrCount=0;
  EvalQuests();
  printf("Case A (fresh): module markers=%d shown=%d icons=%d\n",g_moduleMarkers,g_shownMarkers,g_iconCount);
  for(int i=0;i<g_iconCount;i++) printf("  icon %c on %s\n",g_icons[i].icon,g_objs[g_icons[i].obj].tag);
  // quest started: journal high_stakes=10
  strcpy(g_jr[0].plot,"high_stakes"); g_jr[0].state=10; g_jrCount=1;
  EvalQuests();
  printf("Case B (high_stakes=10): shown=%d icons=%d\n",g_shownMarkers,g_iconCount);
  for(int i=0;i<g_iconCount;i++) printf("  icon %c on %s\n",g_icons[i].icon,g_objs[g_icons[i].obj].tag);
  // 'caller' quest stage 19 -> TSF officer marker (max_stage 19)
  strcpy(g_jr[1].plot,"caller"); g_jr[1].state=15; g_jrCount=2;
  EvalQuests();
  printf("Case C (+caller=15): shown=%d icons=%d\n",g_shownMarkers,g_iconCount);
  for(int i=0;i<g_iconCount;i++) printf("  icon %c on %s\n",g_icons[i].icon,g_objs[g_icons[i].obj].tag);
  g_uiConv=true; EvalQuests(); printf("Case D (conversation): icons=%d\n",g_iconCount);
  g_uiConv=false; g_objs[1].hp=0; EvalQuests();
  printf("Case E (203_TSF2 dead, hp reads sane elsewhere): icons=%d (expect 0)\n",g_iconCount);
  g_anyAliveHp=false; EvalQuests();
  printf("Case F (no creature has hp>0 -> hp unreliable, dead filter off): icons=%d (expect 1)\n",g_iconCount);
  { strcpy(g_modName,"201TEL"); std::string tg,tx; unsigned char ty=0;
    bool ok=FindRouteExit("caller",&tg,&ty,&tx);
    printf("Case G (route caller quest from 201tel): ok=%d exit=%s type=%d text=%s (expect Urban door -> 202tel)\n",ok,tg.c_str(),ty,tx.c_str());
    strcpy(g_modName,"203TEL"); ok=FindRouteExit("caller",&tg,&ty,&tx);
    printf("Case H (already in destination module): ok=%d (expect 0 - quest is here)\n",ok); }
  return 0; }
