import java.util.Scanner;
import java.util.stream.LongStream;

public class Main {
    public static void main(String[] args) throws Exception {
        long n = new Scanner(System.in).nextLong();
        long[] sum = new long[1];
        Thread thread = new Thread(() -> sum[0] = LongStream.rangeClosed(1, n).parallel().sum());
        thread.start();
        thread.join();
        System.gc();
        System.out.println(sum[0]);
    }
}
