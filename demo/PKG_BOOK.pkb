CREATE OR REPLACE PACKAGE BODY PKG_BOOK AS
  PROCEDURE RESERVE(p_qty IN NUMBER) IS
    v_available NUMBER;
  BEGIN
    SELECT available_qty INTO v_available
      FROM book_inventory WHERE book_id = 1 FOR UPDATE;

    IF p_qty > v_available THEN
      raise_application_error(-20042, 'E042');
    END IF;

    UPDATE book_inventory
       SET available_qty = available_qty - p_qty
     WHERE book_id = 1;

    INSERT INTO reservation (book_id, qty) VALUES (1, p_qty);
  END RESERVE;
END PKG_BOOK;
/
