#nullable enable
// Bind source symbols in memory. No project loading, Emit, analyzers or execution.
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Text.Json;

var input = Console.In.ReadToEnd();
var batch = args.Contains("--project");
var files = batch ? JsonSerializer.Deserialize<Dictionary<string,string>>(input)! :
    new Dictionary<string,string>{{"",input}};
var trees=files.Select(f=>CSharpSyntaxTree.ParseText(f.Value,path:f.Key)).ToArray();
var runtime=new[]{typeof(object),typeof(Enumerable),typeof(List<>),typeof(System.Runtime.GCSettings)}
    .Select(t=>t.Assembly.Location).Distinct().Select(p=>MetadataReference.CreateFromFile(p));
var compilation=CSharpCompilation.Create("SourceOnly",trees,runtime,
    new CSharpCompilationOptions(OutputKind.DynamicallyLinkedLibrary));
object Read(SyntaxTree tree) {
var model=compilation.GetSemanticModel(tree,ignoreAccessibility:false);
var root = tree.GetRoot();
var rows = new List<object>();
int Line(SyntaxNode n) => tree.GetLineSpan(n.Span).StartLinePosition.Line + 1;
int Last(SyntaxNode n) => tree.GetLineSpan(n.Span).EndLinePosition.Line + 1;
string? Text(ExpressionSyntax? expr) => expr is LiteralExpressionSyntax lit &&
    lit.IsKind(SyntaxKind.StringLiteralExpression) ? lit.Token.ValueText : null;

foreach (var node in root.DescendantNodes()) {
    var name = node switch {
        MethodDeclarationSyntax m => m.Identifier.ValueText,
        ConstructorDeclarationSyntax c => c.Identifier.ValueText,
        LocalFunctionStatementSyntax f => f.Identifier.ValueText,
        PropertyDeclarationSyntax p => p.Identifier.ValueText,
        _ => null
    };
    if (String.IsNullOrWhiteSpace(name)) continue;
    var types = node.Ancestors().OfType<TypeDeclarationSyntax>().Reverse().Select(t => t.Identifier.ValueText);
    var routes = node.ChildNodes().OfType<AttributeListSyntax>().Select(a => a.ToString());
    var sites = new List<object>();
    var calls = new HashSet<string>();
    var errors = new List<int>();
    var guards=new List<object>();
    foreach (var child in node.DescendantNodes(n => n == node || n is not LocalFunctionStatementSyntax)) {
        string? target = null, value = null;
        switch(child) {
            case InvocationExpressionSyntax i:
                target = i.Expression.ToString();
                calls.Add(i.Expression.GetLastToken().ValueText);
                value = Text(i.ArgumentList.Arguments.FirstOrDefault()?.Expression);
                break;
            case AssignmentExpressionSyntax a when a.Left.GetLastToken().ValueText == "CommandText":
                target = "CommandText";
                value = Text(a.Right);
                break;
            case ObjectCreationExpressionSyntax cmd when cmd.Type.GetLastToken().ValueText.EndsWith("Command"):
                target = "CommandText";
                value = Text(cmd.ArgumentList?.Arguments.FirstOrDefault()?.Expression);
                break;
            case ThrowStatementSyntax:
            case ThrowExpressionSyntax:
                errors.Add(Line(child));
                guards.Add(new {line=Line(child), conditions=SqlSyntax.Guards(child,node).Select(g=>g.label),
                    message=child.DescendantNodes().OfType<LiteralExpressionSyntax>().Select(t=>Text(t)).FirstOrDefault(t=>t!=null)});
                continue;
            default: continue;
        }
        var resolved=child is InvocationExpressionSyntax inv ? SqlSyntax.Resolve(inv,model) : null;
        sites.Add(new {target,value,start=Line(child),end=Last(child),resolved});
    }
    rows.Add(new {
        name=string.Join(".",types.Append(name)), start=Line(node), end=Last(node),
        routes=string.Join(" ",routes), calls=calls.Take(500), errors, sites, guards,offset=node.SpanStart,flow=SqlSyntax.Flow(node,model)
    });
}
return new {
    format=60, fields=SqlSyntax.Fields(root), rows, diagnostics=tree.GetDiagnostics().Count(d=>d.Severity==DiagnosticSeverity.Error),
    events=root.DescendantNodes().OfType<AssignmentExpressionSyntax>()
        .Where(a=>a.IsKind(SyntaxKind.AddAssignmentExpression) && a.Left is MemberAccessExpressionSyntax && (a.Right is IdentifierNameSyntax || a.Right is MemberAccessExpressionSyntax || a.Right is ObjectCreationExpressionSyntax))
        .Select(a=>new {line=Line(a), source=a.Left.ToString(), handler=a.Right.DescendantTokens().LastOrDefault(t=>t.IsKind(SyntaxKind.IdentifierToken)).ValueText})
};
}
object result=batch ? trees.ToDictionary(t=>t.FilePath,t=>Read(t)) : Read(trees[0]);
Console.Write(JsonSerializer.Serialize(result,new JsonSerializerOptions { MaxDepth=128 }));
