#nullable enable
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;

// A small, versioned expression tree. No compilation, reflection or invocation.
static class SqlSyntax
{
    static int Line(SyntaxNode n) => n.GetLocation().GetLineSpan().StartLinePosition.Line + 1;

    static string Name(ExpressionSyntax expr) => expr switch {
        MemberAccessExpressionSyntax m => Name(m.Expression)+"."+m.Name.Identifier.ValueText,
        SimpleNameSyntax n => n.Identifier.ValueText,
        ThisExpressionSyntax => "this",
        MemberBindingExpressionSyntax b => b.Name.Identifier.ValueText,
        _ => "?"
    };

    public record Guard(int id, int arm, int count, string label);
    public static Guard[] Guards(SyntaxNode n,SyntaxNode owner) {
        var result=new List<Guard>();
        foreach(var p in n.Ancestors().TakeWhile(a=>a!=owner)){
            if(p is IfStatementSyntax f && !f.Condition.Span.Contains(n.Span)){
                var then=f.Statement.Span.Contains(n.Span);
                result.Add(new Guard(f.SpanStart,then?0:1,2,then?f.Condition.ToString():"!("+f.Condition+")"));
            } else if (p is SwitchSectionSyntax sec && sec.Parent is SwitchStatementSyntax sw) {
                result.Add(new Guard(sw.SpanStart,sw.Sections.IndexOf(sec),
                    sw.Sections.Count+(sw.Sections.Any(s=>s.Labels.Any(l=>l is DefaultSwitchLabelSyntax))?0:1),
                    sw.Expression+" / "+String.Join(" ",sec.Labels)));
            }
        }
        result.Reverse();
        return result.ToArray();
    }
    public static object? Resolve(InvocationExpressionSyntax inv,SemanticModel model){
        var info=model.GetSymbolInfo(inv);
        if(info.Symbol is not IMethodSymbol symbol) return null;
        var decl=(symbol.ReducedFrom??symbol).OriginalDefinition.DeclaringSyntaxReferences;
        if(decl.Length!=1)return null;
        var n=decl[0].GetSyntax();
        return new {path=n.SyntaxTree.FilePath,offset=n.SpanStart,line=Line(n),
            signature=symbol.ToDisplayString(),dispatch=symbol.IsAbstract||symbol.IsVirtual||symbol.ContainingType.TypeKind==TypeKind.Interface};
    }
    static object Expr(ExpressionSyntax? e, SemanticModel? model=null, int depth=0) {
        if (depth>20 || e is null) return new object[]{"?"};
        object Next(ExpressionSyntax? x) => Expr(x,model,depth+1);
        object[] Args(BaseArgumentListSyntax? a) => a == null ? Array.Empty<object>() :
            a.Arguments.Select(x => Next(x.Expression)).ToArray();
        switch(e) {
            case LiteralExpressionSyntax x when x.IsKind(SyntaxKind.StringLiteralExpression) ||
                x.IsKind(SyntaxKind.CharacterLiteralExpression):
                return new object[]{"s",x.Token.ValueText};
            case IdentifierNameSyntax:
            case MemberAccessExpressionSyntax:
                return new object[]{"v", Name(e)};
            case ParenthesizedExpressionSyntax x: return Next(x.Expression);
            case CastExpressionSyntax x: return Next(x.Expression);
            case AwaitExpressionSyntax x: return Next(x.Expression);
            case PostfixUnaryExpressionSyntax x when x.IsKind(SyntaxKind.SuppressNullableWarningExpression):
                return Next(x.Operand);
            case BinaryExpressionSyntax x when x.IsKind(SyntaxKind.AddExpression): {
                var tail = new List<object>();
                ExpressionSyntax current=x;
                while (current is BinaryExpressionSyntax add && add.IsKind(SyntaxKind.AddExpression)) {
                    tail.Add(Next(add.Right));
                    current=add.Left;
                }
                tail.Add(Next(current));
                tail.Reverse();
                return new object[]{"+",tail};
            }
            case InterpolatedStringExpressionSyntax x:
                return new object[]{"+",x.Contents.Select(part=>part switch {
                    InterpolatedStringTextSyntax text => (object)new object[]{"s",text.TextToken.ValueText},
                    InterpolationSyntax i => Next(i.Expression),
                    _ => new object[]{"?"}
                }).ToArray()};
            case ConditionalExpressionSyntax x: return new object[]{"choice",Next(x.WhenTrue),Next(x.WhenFalse),x.SpanStart,x.Condition.ToString()};
            case ObjectCreationExpressionSyntax x: return new object[]{"new",x.Type.GetLastToken().ValueText,Args(x.ArgumentList)};
            case InvocationExpressionSyntax x: {
                var recv=(x.Expression as MemberAccessExpressionSyntax)?.Expression;
                var target=Name(x.Expression);
                return new object[]{"call",target,Args(x.ArgumentList),
                    recv is InvocationExpressionSyntax or ObjectCreationExpressionSyntax ? Next(recv) : new object[]{"?"},
                    x.ArgumentList.Arguments.Select(a=>a.NameColon?.Name.Identifier.ValueText ?? "").ToArray(),model==null ? null! : Resolve(x,model)!};
            }
            default: return new object[]{"?"};
        }
    }

    static bool Conditional(SyntaxNode n, SyntaxNode owner) =>
        n.Ancestors().TakeWhile(a=>a!=owner).Any(a=>a is IfStatementSyntax or SwitchSectionSyntax
            or ForStatementSyntax or ForEachStatementSyntax or WhileStatementSyntax or DoStatementSyntax
            or AnonymousFunctionExpressionSyntax or CatchClauseSyntax or ConditionalExpressionSyntax);

    public static object Flow(SyntaxNode node,SemanticModel model) {
        var ops=new List<object>();
        var args=node.ChildNodes().OfType<ParameterListSyntax>().FirstOrDefault()?.Parameters
            .Select(x=>x.Identifier.ValueText).ToArray() ?? Array.Empty<string>();
        void Op(SyntaxNode n,string mode,string key,ExpressionSyntax? value){
            ops.Add(new {mode,key,expr=Expr(value,model),line=Line(n),at=n.SpanStart,guards=Guards(n,node),conditional=Conditional(n,node)});
        }
        foreach (var n in node.DescendantNodes(n=>n==node || n is not LocalFunctionStatementSyntax)) {
            switch(n) {
                case VariableDeclaratorSyntax v:
                    Op(n,"set",v.Identifier.ValueText,v.Initializer?.Value);break;
                case AssignmentExpressionSyntax a:
                    var k=Name(a.Left);
                    if (k.Split('.').Last()=="CommandText") Op(n,"sql",k,a.Right);
                    else if (k!="?") Op(n,a.IsKind(SyntaxKind.AddAssignmentExpression)?"append":"set",k,a.Right);
                    break;
                case ObjectCreationExpressionSyntax c when c.Type.GetLastToken().ValueText.EndsWith("Command"):
                    if (c.ArgumentList?.Arguments.Count>0)
                        Op(n,"sql",c.Type.GetLastToken().ValueText,c.ArgumentList.Arguments[0].Expression);
                    break;
                case InvocationExpressionSyntax i:
                    Op(n,"call",Name(i.Expression),i);break;
                case ReturnStatementSyntax r when r.Expression!=null:
                    Op(n,"return","",r.Expression);break;
                case ArrowExpressionClauseSyntax arrow:
                    Op(n,"return","",arrow.Expression);break;
            }
        }
        return new {args,ops};
    }

    public static IEnumerable<object> Fields(SyntaxNode root) {
        foreach (var f in root.DescendantNodes().OfType<FieldDeclarationSyntax>()) {
            var owner=String.Join(".",f.Ancestors().OfType<TypeDeclarationSyntax>().Reverse().Select(t=>t.Identifier.ValueText));
            foreach(var v in f.Declaration.Variables)
                if (v.Initializer!=null) yield return new {key=owner+"."+v.Identifier.ValueText, line=Line(v),
                    expr=Expr(v.Initializer.Value), frozen=f.Modifiers.Any(m=>m.IsKind(SyntaxKind.ConstKeyword)
                    || m.IsKind(SyntaxKind.ReadOnlyKeyword))};
        }
    }
}
