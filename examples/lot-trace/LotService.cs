// Synthetic, source-only fixture. Database objects and framework calls are illustrative.
public class LotService {
    private string EventTable(bool history) {
        if (history) return "PROD.ZX_LOT_EVT_HIST";
        return "PROD.ZX_LOT_EVT";
    }

    [HttpGet("lots")]
    public void Load(bool history) {
        var mode = ConfigurationManager.AppSettings["LotMode"];
        if (mode == null) throw new Exception("E_MODE");
        var sql = @"WITH evt AS (
            SELECT e.LOT_ID FROM " + EventTable(history) + @" e
            JOIN PROD.MACHINE m ON m.ID = e.EQP_ID
            WHERE EXISTS (SELECT 1 FROM PROD.STEP s WHERE s.ID=e.STEP_ID)
        ) SELECT l.ID, l.QTY FROM PROD.LOT l JOIN evt x ON x.LOT_ID = l.ID";
        cmd.CommandText = sql;
        cmd.ExecuteReader();
        Db.Call("ARCHIVE_LOT");
    }

    public void Review() {
        unknown.LoadRecords("SELECT ID FROM PROD.OPTIONAL_QUEUE");
    }
}
