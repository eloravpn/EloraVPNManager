import { useSelector } from 'react-redux';

const useMe = () => useSelector((state) => state.me);

export default useMe;
