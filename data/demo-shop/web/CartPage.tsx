export function CartPage() {
  return <main />;
}

function CartTotal(props: { total: number }) {
  return <output>{props.total}</output>;
}
