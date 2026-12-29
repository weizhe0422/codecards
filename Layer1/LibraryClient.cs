// Static analysis fixture. No database or build dependencies required.
public class LibraryClient
{
    public void Submit(int quantity)
    {
        if (quantity <= 0) throw new ArgumentException("E041");
        Reserve(quantity);
    }

    private void Reserve(int quantity)
    {
        Db.Call("PKG_BOOK.RESERVE", quantity);
    }
}
