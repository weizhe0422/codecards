// Syntax only. Never resolve a project, run an analyzer, or execute source.
using Microsoft.CodeAnalysis;
using Microsoft.CodeAnalysis.CSharp;
using Microsoft.CodeAnalysis.CSharp.Syntax;
using System.Text.Json;

var tree = CSharpSyntaxTree.ParseText(Console.In.ReadToEnd());
var root = tree.GetRoot();
var rows = new List<object>();
int Line(SyntaxNode n) => tree.GetLineSpan(n.Span).StartLinePosition.Line + 1;
foreach (var node in root.DescendantNodes()) {
    var name = node switch {
        MethodDeclarationSyntax m => m.Identifier.ValueText,
        ConstructorDeclarationSyntax c => c.Identifier.ValueText,
        LocalFunctionStatementSyntax f => f.Identifier.ValueText,
        PropertyDeclarationSyntax p => p.Identifier.ValueText,
        _ => null
    };
    if (name == null) continue;
    var types = node.Ancestors().OfType<TypeDeclarationSyntax>().Reverse().Select(t => t.Identifier.ValueText);
    var routes = node.ChildNodes().OfType<AttributeListSyntax>().Select(a => a.ToString());
    rows.Add(new {
        name=string.Join(".",types.Append(name)), start=Line(node),
        end=tree.GetLineSpan(node.Span).EndLinePosition.Line+1,
        routes=string.Join(" ",routes),
        calls=node.DescendantNodes().OfType<InvocationExpressionSyntax>()
            .Select(i=>i.Expression.GetLastToken().ValueText).Distinct().Take(500),
        errors=node.DescendantNodes().Where(x=>x is ThrowStatementSyntax or ThrowExpressionSyntax).Select(Line)
    });
}
Console.Write(JsonSerializer.Serialize(new {
    rows, diagnostics=tree.GetDiagnostics().Count(d=>d.Severity==DiagnosticSeverity.Error),
    events=root.DescendantNodes().OfType<AssignmentExpressionSyntax>()
        .Where(a=>a.IsKind(SyntaxKind.AddAssignmentExpression))
        .Select(a=>new {line=Line(a), source=a.Left.ToString(), handler=a.Right.DescendantTokens().LastOrDefault(t=>t.IsKind(SyntaxKind.IdentifierToken)).ValueText})
}));
