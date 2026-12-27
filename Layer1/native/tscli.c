// Minimal line protocol. Only read the staged file, never evaluate the input.
#include <tree_sitter/api.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
extern const TSLanguage *tree_sitter_pascal(void);
static char *src;
static TSNode field(TSNode n, const char *k) {
  return ts_node_child_by_field_name(n,k,(uint32_t)strlen(k));
}
static void print_node(TSNode n) {
  if(ts_node_is_null(n))return;
  for(uint32_t j=ts_node_start_byte(n);j<ts_node_end_byte(n);++j)
    if((unsigned char)src[j]>32) putchar((unsigned char)src[j]);
}
static int type_is(TSNode n,const char *name) {return !strcmp(ts_node_type(n),name);}
static void method(TSNode n) {
  TSNode h=field(n,"header"), b=field(n,"body");
  if(ts_node_is_null(h)||ts_node_is_null(b)||ts_node_is_null(field(h,"name")))return;
  printf("%u\t%u\t",ts_node_start_point(h).row+1,ts_node_end_point(b).row+1);
  print_node(field(h,"name")); putchar('\t');
  TSNode args=field(h,"args");
  int sep=0;
  if(!ts_node_is_null(args)) for(uint32_t i=0;i<ts_node_named_child_count(args);i++){
    TSNode p=ts_node_named_child(args,i);
    if(!type_is(p,"declArg"))continue;
    const char *mode="";
    for(uint32_t j=0;j<ts_node_child_count(p);j++){
      TSNode k=ts_node_child(p,j);
      if(type_is(k,"kOut"))mode="out:";
      if(type_is(k,"kVar"))mode="var:";
      if(type_is(k,"kConst"))mode="const:";
      const char *label=ts_node_field_name_for_child(p,j);
      if(label&&!strcmp(label,"name")&&type_is(k,"identifier")){
        if(sep++)putchar(',');
        fputs(mode,stdout);print_node(k); putchar(':');print_node(field(p,"type"));
      }
    }
  }
  putchar('\t');print_node(field(h,"type"));putchar('\n');
}
int main(void){
  FILE *file=fopen("input.pas","rb"); if(!file)return 1;
  fseek(file,0,SEEK_END);long len=ftell(file);rewind(file);
  if(len<0||len>67108864)return 2;
  src=malloc(len+1);if(!src||fread(src,1,len,file)!=(size_t)len)return 3;
  fclose(file);src[len]=0;
  TSParser *parser=ts_parser_new();
  if(!ts_parser_set_language(parser,tree_sitter_pascal()))return 4;
  TSTree *tree=ts_parser_parse_string(parser,NULL,src,len); if(!tree)return 5;
  TSTreeCursor c=ts_tree_cursor_new(ts_tree_root_node(tree));
  int issues=0;
  for(;;){
    TSNode node=ts_tree_cursor_current_node(&c);
    if((ts_node_is_error(node)||ts_node_is_missing(node)) && issues++<10)
      fprintf(stderr,"L%u syntax error\n",ts_node_start_point(node).row+1);
    if(type_is(node,"defProc")&&!ts_node_has_error(node))method(node);
    if(ts_tree_cursor_goto_first_child(&c)) continue;
    while(!ts_tree_cursor_goto_next_sibling(&c))
      if(!ts_tree_cursor_goto_parent(&c))goto done;
  }
done:
  ts_tree_cursor_delete(&c);ts_tree_delete(tree);ts_parser_delete(parser);free(src);return 0;
}
