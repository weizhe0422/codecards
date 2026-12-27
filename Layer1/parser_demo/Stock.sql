CREATE OR REPLACE PROCEDURE CheckStock(p_qty IN NUMBER) IS
  n NUMBER;
BEGIN
  SELECT count(*) INTO n FROM book_inventory;
  IF p_qty > n THEN
    raise_application_error(-20042, 'E042');
  END IF;
  IF p_qty < 0 THEN
    raise_application_error(-20043, 'Qty=' || p_qty);
  END IF;
END CheckStock;
/
